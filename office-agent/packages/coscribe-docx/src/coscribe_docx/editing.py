"""Plain paragraph replacements bound to an inspected Word file and its original text."""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from copy import deepcopy
from dataclasses import dataclass
from difflib import SequenceMatcher
from hashlib import sha256
from io import BytesIO
from itertools import groupby
from threading import Lock
from typing import TYPE_CHECKING, Any
from zipfile import ZipFile

from lxml import etree

from .fields import body_fields, compare_fields
from .inspection import MAX_PARAGRAPHS, MAX_TEXT, inspect_package, locations
from .package import Package, W, serialized
from .text_map import ParagraphText, fields_into, read_paragraph
from .verification import check_paragraphs, checked_receipt

if TYPE_CHECKING:
    from coscribe_docx_tracks.spans import Change, Plan

_WORD_SCHEMA_LOCK = Lock()
_SPACE = "{http://www.w3.org/XML/1998/namespace}space"
_FIELDS = {W + tag for tag in ("fldChar", "instrText", "fldSimple", "sdt")}
_REVISIONS = {W + tag for tag in ("ins", "del", "moveFrom", "moveTo", "rPrChange", "pPrChange")}


class EditRefused(ValueError):
    """A refusal that hosts can display without exposing file contents or parser details."""


class StaleRevision(EditRefused):
    """The source or target no longer matches the inspection."""


@dataclass(frozen=True)
class ParagraphReplacement:
    paragraph: int
    old_text: str
    new_text: str


@dataclass(frozen=True)
class EditResult:
    data: bytes
    revision: str
    changed_members: tuple[str, ...]
    receipt: dict[str, list[str]]


def _requests(operations: Sequence[ParagraphReplacement]) -> dict[int, ParagraphReplacement]:
    if not 1 <= len(operations) <= MAX_PARAGRAPHS:
        raise EditRefused(f"Supply 1 to {MAX_PARAGRAPHS} paragraph replacements.")
    requests: dict[int, ParagraphReplacement] = {}
    old_size = new_size = 0
    for op in operations:
        if (
            not isinstance(op, ParagraphReplacement)
            or type(op.paragraph) is not int
            or op.paragraph < 1
        ):
            raise EditRefused("Expected a one-based paragraph number.")
        if op.paragraph in requests:
            raise EditRefused(f"Duplicate target for paragraph {op.paragraph}.")
        if not isinstance(op.old_text, str) or not isinstance(op.new_text, str):
            raise EditRefused(f"Expected strings for paragraph {op.paragraph}.")
        if not op.old_text:
            raise EditRefused(f"Paragraph {op.paragraph} needs non-empty original text.")
        if op.old_text == op.new_text:
            raise EditRefused(f"No change requested for paragraph {op.paragraph}.")
        old_size += len(op.old_text)
        new_size += len(op.new_text)
        if max(old_size, new_size) > MAX_TEXT:
            raise EditRefused(
                f"Original and replacement text are limited to {MAX_TEXT} characters."
            )
        if "\r" in op.new_text:
            raise EditRefused("Use a newline for an in-paragraph line break.")
        requests[op.paragraph] = op
    return requests


def _bind(package: Package, requests: dict[int, ParagraphReplacement]) -> dict[int, Any]:
    found = {}
    for element, item in locations(package):
        op = requests.get(item.paragraph)
        if op is None:
            continue
        if item.reason:
            raise EditRefused(f"Paragraph {item.paragraph} is read-only. {item.reason}")
        if item.text != op.old_text:
            raise StaleRevision(f"Original text does not match paragraph {item.paragraph}.")
        found[item.paragraph] = element
        if len(found) == len(requests):
            break
    if missing := requests.keys() - found.keys():
        raise EditRefused(f"Missing or hidden paragraph {min(missing)}.")
    return found


def _changes(paragraph: ParagraphText, op: ParagraphReplacement) -> Iterator[Change]:
    from coscribe_docx_tracks.spans import Change, _look

    old, new = op.old_text, op.new_text
    # A word can have several styles, particularly where there are no spaces
    # between words. Keep the unchanged characters on their own original runs.
    first, last = 0, 0
    while first < min(len(old), len(new)) and old[first] == new[first]:
        first += 1
    while last < min(len(old), len(new)) - first and old[-last - 1] == new[-last - 1]:
        last += 1
    removed = old[first : len(old) - last]
    inserted = new[first : len(new) - last]
    # Bound the work for repeated characters after trimming the unchanged ends.
    if len(removed) * len(inserted) > 1_000_000:
        raise EditRefused(f"Paragraph {op.paragraph} needs a smaller text change.")
    for tag, i, j, k, end in SequenceMatcher(None, removed, inserted, autojunk=False).get_opcodes():
        if tag == "equal":
            continue
        start, stop = first + i, first + j
        gone = paragraph.characters[start:stop]
        for char in gone:
            if char.element.tag == W + "br" and char.element.get(W + "type") in ("column", "page"):
                raise EditRefused(
                    f"Cannot change a page or column break in paragraph {op.paragraph}."
                )
        added = inserted[k:end]
        runs = {c.run for c in gone}
        if added and len(runs) > 1:
            if len(added) == len(gone):
                # Keep each character on its own side of a style or link boundary.
                at = 0
                for _, letters in groupby(gone, key=lambda c: c.run):
                    stop_at = at + sum(1 for _ in letters)
                    yield Change(start + at, start + stop_at, added[at:stop_at], False)
                    at = stop_at
                continue
            if len({(run.getparent(), _look(run)) for run in runs}) != 1:
                raise EditRefused(f"Ambiguous formatting across runs in paragraph {op.paragraph}.")
        yield Change(start, stop, added, start > 0)


def _replace(document: Any, element: Any, op: ParagraphReplacement) -> Plan:
    from coscribe_docx_tracks.spans import Plan, write

    paragraph = read_paragraph(element)
    if paragraph.text != op.old_text or any(obj.shown for obj in paragraph.objects):
        raise EditRefused(f"Paragraph {op.paragraph} contains unsupported non-text content.")
    spaces = {t: t.get(_SPACE) for t in element.iter(W + "t")}
    plan = Plan(paragraph, tracked=False)
    write(document, paragraph, list(_changes(paragraph, op)), plan)
    # The run writer sets xml:space on every replacement. Keep the original
    # representation where Word needs no new protection for edge whitespace.
    for text, space in spaces.items():
        if space is None and text.text and text.text.strip() == text.text:
            text.attrib.pop(_SPACE, None)
    return plan


def _write(data: bytes, main: str, body: bytes) -> bytes:
    out = BytesIO()
    with ZipFile(BytesIO(data)) as source, ZipFile(out, "w") as copy:
        copy.comment = source.comment
        for info in source.infolist():
            copy.writestr(info, body if info.filename == main else source.read(info))
    return out.getvalue()


def _check_parts(data: bytes, candidate: bytes, main: str) -> bytes:
    with ZipFile(BytesIO(data)) as before, ZipFile(BytesIO(candidate)) as saved:
        if before.namelist() != saved.namelist() or before.comment != saved.comment:
            raise ValueError("Word save refused, the package parts changed.")
        for name in before.namelist():
            if name != main and before.read(name) != saved.read(name):
                raise ValueError(f"Word save refused, collateral changes to {name}.")
        return saved.read(main)


def _validate_xml(document: Any, *, original: bool) -> None:
    from coscribe_docx_tracks._ooxml import WORD_SCHEMA, ooxml_errors

    # The schema walker needs element names. Ignore XML comments and processing
    # instructions only in its private view, never in the bytes written or compared.
    view = document
    if next(document.iter(etree.Comment, etree.ProcessingInstruction), None) is not None:
        view = deepcopy(document)
        etree.strip_elements(view, etree.Comment, etree.ProcessingInstruction, with_tail=False)
    # lxml stores the last validation's error log on the cached schema. A valid
    # file checked in another thread must not clear this file's errors.
    with _WORD_SCHEMA_LOCK:
        errors = ooxml_errors(view, WORD_SCHEMA)
    if errors:
        # Raw validation messages may quote the user's document.
        where = "original Word file" if original else "edited Word copy"
        raise EditRefused(
            f"The {where} fails Word XML schema validation "
            f"({len(errors)} format {'error' if len(errors) == 1 else 'errors'}). "
            "No copy was saved."
        )


def edit_document(
    data: bytes, revision: str, operations: Sequence[ParagraphReplacement]
) -> EditResult:
    """Check all targets against one revision, then verify the entire saved package."""
    if sha256(data).hexdigest() != revision:
        raise StaleRevision("The Word file changed. Inspect it again.")
    requests = _requests(operations)
    package, refusal = inspect_package(data)
    if refusal:
        raise EditRefused(refusal)
    targets = _bind(package, requests)
    document = package.document
    into = fields_into(document)
    for index, element in targets.items():
        if element in into or next(element.iter(*_FIELDS), None) is not None:
            raise EditRefused(f"Paragraph {index} contains a field or content control.")
        if (
            any(e.tag in _REVISIONS for e in element.iterancestors())
            or next(element.iter(*_REVISIONS), None) is not None
        ):
            raise EditRefused(f"Paragraph {index} contains pending revisions.")
    # A verified copy must start from a valid document. An edit cannot waive
    # an existing fault or silently repair an unrelated part of the source.
    _validate_xml(document, original=True)
    plans = {
        element: _replace(document, element, requests[index]) for index, element in targets.items()
    }
    # Preserve processing instructions and comments outside the document element too.
    body = serialized(document.getroottree())
    planned = body_fields(body)
    selected = {f"paragraph {number}" for number in targets}
    candidate = _write(data, package.main, body)
    written = _check_parts(data, candidate, package.main)
    saved, refusal = inspect_package(candidate)
    if refusal:
        raise EditRefused(refusal)
    before, after = compare_fields(data, candidate)
    receipt = checked_receipt(before, after, selected, set(), planned)
    if written != body:
        raise ValueError(f"Word save refused, unexpected serialization of {package.main}.")
    check_paragraphs(data, candidate, package.main, document, plans)
    # Check the caller's values independently of the run writer's change plan.
    remaining = set(requests)
    for _, item in locations(saved):
        if item.paragraph not in remaining:
            continue
        if item.reason or item.text != requests[item.paragraph].new_text:
            raise ValueError(f"Word save refused, wrong result in paragraph {item.paragraph}.")
        remaining.remove(item.paragraph)
        if not remaining:
            break
    if remaining:
        raise ValueError(f"Word save refused, missing paragraph {min(remaining)}.")
    _validate_xml(saved.document, original=False)
    return EditResult(candidate, sha256(candidate).hexdigest(), (package.main,), receipt)

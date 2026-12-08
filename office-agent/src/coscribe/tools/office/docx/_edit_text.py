"""Edit and MultiEdit on a Word file: replace text inside a paragraph, in place, keeping the
runs around it and their formatting (decision 0063: Edit works on every format it can)."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any

from ..._native_docx_tracks._constants import W, _preserve
from ..._native_docx_tracks.tracks import _collapse_diff, _flatten_para, _norm
from ._xml import _toc_result_paragraphs

# Read shows a Word file as markdown, so an old_text copied from it can carry marks the
# document's own text does not have.
_LINE_MARKS = re.compile(r"^\s{0,3}(?:#{1,6}\s+|[-*+]\s+|\d+[.)]\s+|>\s*)", re.MULTILINE)
_EMPHASIS = re.compile(r"(\*\*|__|`)(.+?)\1")
_SINGLE_EMPHASIS = re.compile(r"(?<![\w*])([*_])(?=\S)(.+?)(?<=\S)\1(?![\w*])")
_ESCAPED = re.compile(r"\\([\\`*_{}\[\]()#+\-.!|<>])")


def without_markdown(text: str) -> str:
    """`text` without the heading, list, emphasis and escape marks Read's markdown adds."""
    text = _LINE_MARKS.sub("", text)
    text = _EMPHASIS.sub(r"\2", text)
    text = _SINGLE_EMPHASIS.sub(r"\2", text)
    return _ESCAPED.sub(r"\1", text)


def _paragraphs(document_element: Any) -> list[Any]:
    toc = _toc_result_paragraphs(document_element)
    return [p for p in document_element.iter(f"{W}p") if p not in toc]


def _starts(normalized: str, find: str, start: int = 0) -> list[int]:
    found: list[int] = []
    at = normalized.find(find, start)
    while at != -1:
        found.append(at)
        at = normalized.find(find, at + len(find))
    return found


def _count(paragraphs: list[Any], find: str) -> list[tuple[Any, list[int]]]:
    """Each paragraph holding `find`, with where it starts in the paragraph's normalized text."""
    counted = []
    for paragraph in paragraphs:
        text = "".join(slot.char for slot in _flatten_para(paragraph))
        if starts := _starts(_norm(text)[0], find):
            counted.append((paragraph, starts))
    return counted


def _characters(paragraph: Any) -> tuple[str, list[tuple[Any, int]]]:
    """The paragraph's text, and for each of its characters the `w:t` holding it and where.
    An edit changes those `w:t` in place, so a run's tabs, breaks and pictures stay."""
    slots = _flatten_para(paragraph)
    places: list[tuple[Any, int]] = []
    runs: list[Any] = []
    for slot in slots:
        if not runs or slot.run_el is not runs[-1]:
            runs.append(slot.run_el)
    for run in runs:
        for element in run.findall(f"{W}t"):
            places += [(element, offset) for offset in range(len(element.text or ""))]
    return "".join(slot.char for slot in slots), places


def _replace_span(places: list[tuple[Any, int]], begin: int, found: str, new: str) -> None:
    """Replace only the words of `found` (starting at character `begin`) that `new` changes;
    the new words go into the `w:t` of the first word they replace, and so wear its formatting,
    or after the character before them when nothing is replaced."""
    leading, deleted, inserted, _ = _collapse_diff(found, new)
    first = begin + len(leading)
    gone = places[first : first + len(deleted)]
    if deleted:
        anchor, at = places[first]
    elif first:
        anchor, at = places[first - 1][0], places[first - 1][1] + 1
    else:
        anchor, at = places[0]
    for element in {element for element, _ in gone} | {anchor}:
        dropped = {offset for held, offset in gone if held is element}
        text = element.text or ""
        kept = [(i, ch) for i, ch in enumerate(text) if i not in dropped]
        if element is anchor:
            before = "".join(ch for i, ch in kept if i < at)
            after = "".join(ch for i, ch in kept if i >= at)
            _preserve(element, before + inserted + after)
        else:
            _preserve(element, "".join(ch for _, ch in kept))


def _apply(counted: list[tuple[Any, list[int]]], old: str, new: str) -> None:
    """From each paragraph's last match back to its first, so an edit never moves the
    characters of a match still to come."""
    length = len(_norm(old)[0])
    for paragraph, starts in counted:
        text, places = _characters(paragraph)
        original = _norm(text)[1]
        for at in reversed(starts):
            begin, end = original[at], original[at + length - 1] + 1
            _replace_span(places, begin, text[begin:end], new)


def _searchable(old: str, label: str) -> str:
    find = _norm(old)[0]
    if not find:
        raise ValueError(f"{label} is empty.")
    return find


def _one_edit(paragraphs: list[Any], label: str, edit: Mapping[str, Any]) -> tuple[int, bool]:
    """`label` names the edit in an error: "old_text" for Edit, "edit 2's old_text" for
    MultiEdit."""
    old, new = edit.get("old_text"), edit.get("new_text")
    if not isinstance(old, str) or not old.strip():
        raise ValueError(f"{label} is empty.")
    if not isinstance(new, str):
        missing = label.replace("old_text", "new_text")
        raise ValueError(f'{missing} is missing (to delete the text, pass "").')
    if old == new:
        raise ValueError(f"{label} and its new_text are identical -- nothing to change.")
    plain = False
    if "\n" in without_markdown(old).strip():
        raise ValueError(
            f"{label} spans more than one paragraph; in a Word file an edit changes text "
            "inside one paragraph. Make one edit per paragraph (MultiEdit), or use "
            "EditDocumentStructure to add or remove paragraphs."
        )
    counted = _count(paragraphs, _searchable(old, label))
    if not counted and without_markdown(old) != old:
        old, new, plain = without_markdown(old), without_markdown(new), True
        counted = _count(paragraphs, _searchable(old, label))
    total = sum(len(starts) for _, starts in counted)
    if not total:
        raise ValueError(
            f"{label} was not found in the document. Give the text of one "
            "paragraph as Read shows it, without markdown marks such as #, ** or |."
        )
    if total > 1 and not edit.get("replace_all"):
        raise ValueError(
            f"{label} appears {total} times in the document: add surrounding text "
            "from the same paragraph to make it unique, or set replace_all."
        )
    _apply(counted, old, new)
    return total, plain


def edit_paragraph_text(
    document_element: Any, edits: Sequence[Mapping[str, Any]]
) -> tuple[int, bool]:
    """Apply Edit's `{old_text, new_text, replace_all}` edits to the body of a Word document
    in order, each against the result of the ones before it, and return how many replacements
    were made and whether an old_text matched only without Read's markdown marks. Raises
    before the caller saves when any edit does not apply."""
    if not edits:
        raise ValueError("edits needs at least one {old_text, new_text} edit.")
    paragraphs = _paragraphs(document_element)
    labels = (
        ["old_text"] if len(edits) == 1 else [f"edit {i}'s old_text" for i in range(len(edits))]
    )
    done = [_one_edit(paragraphs, label, edit) for label, edit in zip(labels, edits, strict=True)]
    return sum(total for total, _ in done), any(plain for _, plain in done)

"""Edit and MultiEdit on a Word file: replace text inside a paragraph, in place, keeping the
runs around it and their formatting (decision 0063: Edit works on every format it can)."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any

from coscribe_docx import fields_into, read_paragraph

from ..._native_docx_tracks._constants import W
from ..._native_docx_tracks.spans import Change, Plan, changed_words, write
from ..._native_docx_tracks.tracks import _is_fixed, _norm, _span
from ._locate import _left_out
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


# Each paragraph an edit can name, with the fields that reach into it (`fields_into`).
_Paragraphs = Mapping[Any, Sequence[tuple[Any, str]]]


def _paragraphs(document_element: Any) -> _Paragraphs:
    toc = _toc_result_paragraphs(document_element)
    into = fields_into(document_element)
    return {p: into.get(p, ()) for p in document_element.iter(f"{W}p") if p not in toc}


def _starts(normalized: str, find: str) -> list[int]:
    return [match.start() for match in re.finditer(re.escape(find), normalized)]


def _count(paragraphs: _Paragraphs, find: str) -> list[tuple[Any, list[int]]]:
    """Each paragraph holding `find`, with where it starts in the paragraph's normalized text.
    Text an edit cannot change counts only when `find` is nowhere else in the document."""
    counted: dict[bool, list[tuple[Any, list[int]]]] = {False: [], True: []}
    for paragraph, into in paragraphs.items():
        read = read_paragraph(paragraph, into)
        text, places = _norm(read.text)
        starts: dict[bool, list[int]] = {False: [], True: []}
        for at in _starts(text, find):
            fixed = _is_fixed(read, *_span(read.text, places, at, at + len(find)))
            starts[fixed].append(at)
        for fixed, found in starts.items():
            if found:
                counted[fixed].append((paragraph, found))
    return counted[False] or counted[True]


def _apply(
    document_element: Any,
    paragraphs: _Paragraphs,
    counted: list[tuple[Any, list[int]]],
    old: str,
    new: str,
    plans: dict[Any, Plan],
) -> None:
    length = len(_norm(old)[0])
    for element, starts in counted:
        paragraph = read_paragraph(element, paragraphs[element])
        places = _norm(paragraph.text)[1]
        changes: list[Change] = []
        for at in starts:
            begin, end = _span(paragraph.text, places, at, at + length)
            changes += changed_words(paragraph, begin, end, old, new)
        plan = plans.setdefault(element, Plan(paragraph, tracked=False))
        write(document_element, paragraph, changes, plan, pictures=True)


def _searchable(old: str, label: str) -> str:
    find = _norm(old)[0]
    if not find:
        raise ValueError(f"{label} is empty.")
    return find


def _one_edit(
    document_element: Any,
    paragraphs: _Paragraphs,
    label: str,
    edit: Mapping[str, Any],
    plans: dict[Any, Plan],
) -> tuple[int, bool]:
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
            + _left_out(document_element, _norm(old)[0])
        )
    if total > 1 and not edit.get("replace_all"):
        raise ValueError(
            f"{label} appears {total} times in the document: add surrounding text "
            "from the same paragraph to make it unique, or set replace_all."
        )
    _apply(document_element, paragraphs, counted, old, new, plans)
    return total, plain


def edit_paragraph_text(
    document_element: Any, edits: Sequence[Mapping[str, Any]], plans: dict[Any, Plan]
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
    done = [
        _one_edit(document_element, paragraphs, label, edit, plans)
        for label, edit in zip(labels, edits, strict=True)
    ]
    return sum(total for total, _ in done), any(plain for _, plain in done)

"""Edit and MultiEdit on a Word file: replace text inside a paragraph, in place, keeping the
runs around it and their formatting (decision 0063: Edit works on every format it can)."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any

from ..._native_docx_tracks._constants import W
from ..._native_docx_tracks.tracks import (
    _apply_untracked_deletion,
    _build_run,
    _collapse_diff,
    _flatten_para,
    _norm,
    _widen_insertion,
)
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


def _count(paragraphs: list[Any], find: str) -> list[tuple[Any, int]]:
    counted = []
    for paragraph in paragraphs:
        text = "".join(slot.char for slot in _flatten_para(paragraph))
        if hits := len(_starts(_norm(text)[0], find)):
            counted.append((paragraph, hits))
    return counted


def _replace_span(paragraph: Any, slots: list[Any], start: int, found: str, new: str) -> None:
    leading, deleted, inserted, _ = _widen_insertion(*_collapse_diff(found, new))
    if not deleted:
        return
    first = start + len(leading)
    formatting = slots[first].rpr_bytes
    parent, position = _apply_untracked_deletion(paragraph, first, first + len(deleted), slots)
    if inserted:
        parent.insert(position, _build_run(inserted, formatting))


def _apply(paragraphs: list[Any], counted: list[tuple[Any, int]], old: str, new: str) -> None:
    find, step = _norm(old)[0], len(_norm(new)[0])
    for paragraph, hits in counted:
        cursor = 0
        for _ in range(hits):
            slots = _flatten_para(paragraph)
            text = "".join(slot.char for slot in slots)
            normalized, original = _norm(text)
            starts = _starts(normalized, find, cursor)
            if not starts:
                break
            at = starts[0]
            begin, end = original[at], original[at + len(find) - 1] + 1
            _replace_span(paragraph, slots, begin, text[begin:end], new)
            cursor = at + step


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
    counted = _count(paragraphs, _norm(old)[0])
    if not counted and without_markdown(old) != old:
        old, new, plain = without_markdown(old), without_markdown(new), True
        counted = _count(paragraphs, _norm(old)[0])
    total = sum(hits for _, hits in counted)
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
    _apply(paragraphs, counted, old, new)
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

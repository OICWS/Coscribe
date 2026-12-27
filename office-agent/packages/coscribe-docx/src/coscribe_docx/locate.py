"""Finds the one paragraph a text edit names, by its text and the text around it."""

from __future__ import annotations

from typing import Any

from coscribe_docx_tracks._constants import W14, W, _find_para
from coscribe_docx_tracks.tracks import _find_in_norm, _is_fixed, _norm, _resolve, _span

from .text_map import fields_into, read_paragraph


def _left_out(document_element: Any, needle: str) -> str:
    """What to say when the text is only there with something between its words left out."""
    for paragraph in document_element.iter(f"{W}p"):
        letters = [
            c.text
            for c in read_paragraph(paragraph).characters
            if not (c.fixed or c.field is not None or c.text in "\t\n")
        ]
        if needle in _norm("".join(letters))[0]:
            return (
                " A field, a content control, a tab or a line break stands between its words: "
                "give the text on one side of it."
            )
    return ""


def _editable(matches: list[tuple[Any, bool]]) -> list[Any]:
    """The matches in text an edit can change, or all of them when there is none: each comes
    with whether it is in a field's value or a content control."""
    return [m for m, fixed in matches if not fixed] or [m for m, _ in matches]


def locate_replacement(
    document_element: Any,
    find: str,
    context_before: str,
    context_after: str,
    *,
    ignore_case: bool,
) -> str:
    """Choose a replacement across the document before resolving its run offsets."""
    needle = _norm(find, ignore_case=ignore_case)[0]
    if not needle:
        raise ValueError("find text is empty")
    before = _norm(context_before, ignore_case=ignore_case)[0]
    after = _norm(context_after, ignore_case=ignore_case)[0]
    toc_entries = toc_paragraphs(document_element)[1]
    into = fields_into(document_element)
    plain: list[tuple[Any, bool]] = []
    contextual: list[tuple[Any, bool]] = []
    for paragraph in document_element.iter(f"{W}p"):
        if paragraph in toc_entries:
            continue
        read = read_paragraph(paragraph, into.get(paragraph, ()))
        text, places = _norm(read.text, ignore_case=ignore_case)

        # Count occurrences, including ties inside a single paragraph. The track
        # resolver's paragraph-local fallback would hide those ties elsewhere.
        in_context = _find_in_norm(text, needle, before, after) if before or after else []
        for matches, spans in (
            (plain, _find_in_norm(text, needle, "", "")),
            (contextual, in_context),
        ):
            for start, end in spans:
                fixed = _is_fixed(read, *_span(read.text, places, start, end))
                matches.append((paragraph, fixed))

    if not plain:
        raise ValueError(
            f"Text {find!r} not found in the document." + _left_out(document_element, needle)
        )
    editable = _editable(contextual or plain)
    if len(editable) != 1:
        raise ValueError(
            f"Text {find!r} is ambiguous; provide more specific context_before or context_after"
        )
    target = editable[0]
    para_id: str = target.get(f"{W14}paraId")
    if _find_para(document_element, para_id) is not target:
        raise ValueError("Replacement paragraph ID is ambiguous")
    return para_id


def locate_paragraph(
    document_element: Any,
    find: str,
    context_before: str,
    context_after: str,
    *,
    ignore_case: bool,
) -> str:
    """Return the ``w14:paraId`` of the single paragraph where
    ``tracks.py``'s own per-paragraph ``_resolve`` would unambiguously
    locate ``find`` (respecting ``context_before``/``context_after``) --
    tried against every paragraph in the document, since coscribe's own
    tools address text by its content, not by a paragraph id the caller has
    no way to already know. Raises ``ValueError`` if no paragraph matches,
    or if more than one does."""
    if not find:
        raise ValueError("find text is empty")
    needle, before, after = (
        _norm(text, ignore_case=ignore_case)[0] for text in (find, context_before, context_after)
    )
    located: list[tuple[str, bool]] = []
    in_context: set[bool] = set()
    ambiguous_within: list[str] = []
    toc_entries = toc_paragraphs(document_element)[1]
    into = fields_into(document_element)
    for paragraph in document_element.iter(f"{W}p"):
        if paragraph in toc_entries:
            continue
        para_id = paragraph.get(f"{W14}paraId", "")
        try:
            start, end, read = _resolve(
                paragraph,
                find,
                context_before,
                context_after,
                ignore_case=ignore_case,
                into=into.get(paragraph, ()),
            )
        except ValueError as exc:
            if "Ambiguous" in str(exc):
                ambiguous_within.append(f"paragraph {para_id}: {exc}")
            continue
        fixed = _is_fixed(read, start, end)
        located.append((para_id, fixed))
        if _find_in_norm(_norm(read.text, ignore_case=ignore_case)[0], needle, before, after):
            in_context.add(fixed)

    # A context that fits only the text in a field does not mean the same words elsewhere.
    named_fixed = in_context == {True} and bool(before or after)
    matches = [m for m, _ in located] if named_fixed else _editable(located)
    if not matches:
        if ambiguous_within:
            raise ValueError(
                f"Text {find!r} is ambiguous within a paragraph; provide "
                f"context_before/context_after. " + "; ".join(ambiguous_within)
            )
        raise ValueError(
            f"Text {find!r} not found in the document." + _left_out(document_element, needle)
        )
    if len(matches) > 1:
        raise ValueError(
            f"Text {find!r} found in {len(matches)} different paragraphs; "
            "provide context_before or context_after to disambiguate"
        )
    return matches[0]


def toc_paragraphs(body: Any) -> tuple[set[Any], set[Any]]:
    """The start and result paragraphs of contents lists, which repeat headings."""
    fld_char, instr_text, simple = W + "fldChar", W + "instrText", W + "fldSimple"
    # One entry per open field: [the paragraph it begins in, its instruction, past its separator].
    fields: list[list[Any]] = []
    starts: set[Any] = set()
    inside: set[Any] = set()

    def is_toc(instruction: str) -> bool:
        # Any other field can name a bookmark such as STOCK.
        return (instruction.split() or [""])[0].upper() == "TOC"

    for element in body.iter(fld_char, instr_text, simple, W + "t", W + "delText"):
        paragraph = next(element.iterancestors(W + "p"), None)
        if element.tag == fld_char:
            kind = element.get(W + "fldCharType")
            if kind == "begin":
                fields.append([paragraph, "", False])
            elif kind == "separate" and fields:
                fields[-1][2] = True
            elif kind == "end" and fields:
                fields.pop()
        elif element.tag == instr_text:
            if fields and not fields[-1][2]:
                fields[-1][1] += element.text or ""
                if is_toc(fields[-1][1]):
                    starts.add(fields[-1][0])
        elif element.tag == simple:
            if is_toc(element.get(W + "instr", "")):
                starts.add(paragraph)
                inside.add(paragraph)
        elif paragraph is not None and any(past and is_toc(said) for _, said, past in fields):
            inside.add(paragraph)
    return starts - {None}, inside - {None}

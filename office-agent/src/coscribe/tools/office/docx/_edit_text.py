"""Edit and MultiEdit on a Word file: replace text inside a paragraph, in place, keeping the
runs around it and their formatting (decision 0063: Edit works on every format it can)."""

from __future__ import annotations

import difflib
import re
from collections.abc import Mapping, Sequence
from typing import Any

from ..._native_docx_tracks._constants import W, _preserve
from ..._native_docx_tracks.tracks import _norm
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


def _starts(normalized: str, find: str) -> list[int]:
    return [match.start() for match in re.finditer(re.escape(find), normalized)]


def _count(paragraphs: list[Any], find: str) -> list[tuple[Any, list[int]]]:
    """Each paragraph holding `find`, with where it starts in the paragraph's normalized text."""
    counted = []
    for paragraph in paragraphs:
        if starts := _starts(_norm(_characters(paragraph)[0])[0], find):
            counted.append((paragraph, starts))
    return counted


# Word stores some visible characters as elements rather than w:t offsets.
# In particular, INV<noBreakHyphen>123 must not match INV123.
_HARD_HYPHEN = f"{W}noBreakHyphen"
_RUN_CHARS = {f"{W}tab": "\t", f"{W}br": "\n", f"{W}cr": "\n", _HARD_HYPHEN: "\u2011"}
_Place = tuple[Any, int | None]


def _runs(paragraph: Any) -> list[Any]:
    """The paragraph's runs in reading order, as tracks.py's `_flatten_para` reads them: its
    own, those in a tracked insertion and those in a hyperlink (a deletion's text is gone)."""
    runs = []
    for child in paragraph:
        if child.tag == f"{W}r":
            runs.append(child)
        elif child.tag in (f"{W}ins", f"{W}hyperlink"):
            runs += child.findall(f"{W}r")
    return runs


def _characters(paragraph: Any) -> tuple[str, list[_Place]]:
    """The paragraph's text, and for each character the element holding it: a `w:t` and the
    offset in it, or a single-character run element and None. An edit changes the `w:t` in place, so
    a run's pictures and the separators it does not replace stay."""
    text: list[str] = []
    places: list[_Place] = []
    for run in _runs(paragraph):
        for element in run:
            if element.tag == f"{W}t":
                text.append(element.text or "")
                places += [(element, offset) for offset in range(len(element.text or ""))]
            elif element.tag in _RUN_CHARS:
                text.append(_RUN_CHARS[element.tag])
                places.append((element, None))
    return "".join(text), places


def _new_text_beside(separator: Any, *, after: bool) -> tuple[Any, int]:
    """An empty `w:t` next to a tab or break, in its run, so inserted text lands on the side
    of it the edit meant."""
    element = separator.makeelement(f"{W}t", {})
    (separator.addnext if after else separator.addprevious)(element)
    return element, 0


def _anchor(places: list[_Place], first: int, last: int) -> tuple[Any, int]:
    """Where text inserted in place of characters `first` to `last` goes: the first `w:t`
    character it replaces, else right after the character before it, else right before the
    first character of the paragraph."""
    for element, offset in places[first:last]:
        if offset is not None:
            return element, offset
    element, offset = places[first - 1] if first else places[0]
    if offset is None:
        return _new_text_beside(element, after=bool(first))
    return element, offset + 1 if first else offset


def _splice(places: list[_Place], first: int, last: int, inserted: str) -> None:
    """Characters `first` to `last` give way to `inserted`, which wears the formatting of the
    run it lands in (`_anchor`); a tab or break among them goes too."""
    gone = places[first:last]
    anchor, at = _anchor(places, first, last) if inserted else (None, 0)
    for element, offset in gone:
        if offset is None:
            element.getparent().remove(element)
    texts = {element for element, offset in gone if offset is not None}
    if anchor is not None:
        texts.add(anchor)
    for element in texts:
        dropped = {offset for held, offset in gone if held is element}
        kept = [(i, ch) for i, ch in enumerate(element.text or "") if i not in dropped]
        changed = "".join(ch for _, ch in kept)
        if element is anchor:
            changed = "".join(ch for i, ch in kept if i < at) + inserted
            changed += "".join(ch for i, ch in kept if i >= at)
        _preserve(element, changed)


def _replace_span(places: list[_Place], begin: int, found: str, old: str, new: str) -> None:
    """Replace only the words of `found` (starting at character `begin`) that `new` changes,
    each changed stretch on its own and from the last back, so a word left alone between two
    changes keeps its run."""
    # Keep an existing native hyphen when only a number beside it changes, even if
    # the caller used ordinary hyphens in both arguments. An explicit change of
    # dash spelling is still an edit, not a successful no-op.
    keep_hyphen = "\u2011" in found and re.findall(r"[-\u2011]", old) == re.findall(
        r"[-\u2011]", new
    )
    boundary = r"(\s+|[-\u2011])" if keep_hyphen else r"(\s+)"
    old_words, new_words = re.split(boundary, found), re.split(boundary, new)
    if keep_hyphen:
        # Empty boundary tokens have no document position. Matching them can
        # leave a later insertion anchored to a native hyphen already removed.
        old_words = [word for word in old_words if word]
        new_words = [word for word in new_words if word]
    starts = [0]
    for word in old_words:
        starts.append(starts[-1] + len(word))

    # Whitespace is compared as one key: the match already ignored how much there is and of
    # which kind, and a tab the new text spells as a space must not be replaced by one.
    def key(word: str) -> str:
        if keep_hyphen and word == "\u2011":
            return "-"
        return " " if word.isspace() else word

    old_keys, new_keys = ([key(word) for word in words] for words in (old_words, new_words))
    matcher = difflib.SequenceMatcher(None, old_keys, new_keys, autojunk=False)
    for tag, i1, i2, j1, j2 in reversed(matcher.get_opcodes()):
        if tag != "equal":
            _splice(places, begin + starts[i1], begin + starts[i2], "".join(new_words[j1:j2]))


def _apply(counted: list[tuple[Any, list[int]]], old: str, new: str) -> None:
    """From each paragraph's last match back to its first, so an edit never moves the
    characters of a match still to come."""
    length = len(_norm(old)[0])
    for paragraph, starts in counted:
        text, places = _characters(paragraph)
        original = _norm(text)[1]
        for at in reversed(starts):
            begin, end = original[at], original[at + length - 1] + 1
            # A space the match ends on stands for the whole run of whitespace it collapsed.
            while text[end - 1 : end].isspace() and text[end : end + 1].isspace():
                end += 1
            _replace_span(places, begin, text[begin:end], old, new)


def _searchable(old: str, label: str) -> str:
    find = _norm(old)[0]
    if not find:
        raise ValueError(f"{label} is empty.")
    return find


def _one_edit(
    paragraphs: list[Any], label: str, edit: Mapping[str, Any], targets: set[Any]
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
        )
    if total > 1 and not edit.get("replace_all"):
        raise ValueError(
            f"{label} appears {total} times in the document: add surrounding text "
            "from the same paragraph to make it unique, or set replace_all."
        )
    targets.update(paragraph for paragraph, _ in counted)
    _apply(counted, old, new)
    return total, plain


def edit_paragraph_text(
    document_element: Any, edits: Sequence[Mapping[str, Any]], targets: set[Any]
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
        _one_edit(paragraphs, label, edit, targets)
        for label, edit in zip(labels, edits, strict=True)
    ]
    return sum(total for total, _ in done), any(plain for _, plain in done)

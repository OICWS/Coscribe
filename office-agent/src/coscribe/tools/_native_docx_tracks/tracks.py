"""Track changes mixin: insert, delete, replace, accept, reject.

Adapted from `SecurityRonin/docx-mcp`'s
`docx_mcp/document/tracks.py` -- see this directory's NOTICE.md for the
pinned commit, local changes and MIT license. The `from .base import ...` line was
changed, to `._constants` (a small extract of the names this file imports from
docx-mcp's own `base.py`) -- coscribe supplies its own `TracksMixin` host
(`_require`/`_find_para`/`plans`/`_mark`) wrapping an already-open
`python-docx` document instead of docx-mcp's own unzip/parse/repack lifecycle,
see `office/docx/`'s `_TrackedDocxHost`.

The text is found with a cascading context anchor (full context, then
`context_before`, then `context_after`, then a unique match), ignoring how
whitespace, quotes and dashes are spelled. Reading the paragraph and writing
the change are Coscribe's own: `coscribe_docx.read_paragraph` and `spans.py`.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from coscribe_docx import ParagraphText, fields_into, read_paragraph
from lxml import etree

from ._constants import W, _now_iso
from .spans import Change, Plan, changed_words, joined, line_breaks, refuse_uncuttable, write

# ── Normalisation ─────────────────────────────────────────────────────────────

# Values that are empty strings are REMOVED (invisible chars — no rendered glyph).
# Values that are non-empty are SUBSTITUTED (typographic chars → ASCII equivalent).
_PRENORM_MAP: dict[str, str] = {
    # Typographic quotes → ASCII equivalents (1:1 substitution)
    "\u2018": "'",
    "\u2019": "'",  # left / right single quotation mark
    "\u201a": "'",
    "\u201b": "'",  # single low-9 / high-reversed-9
    "\u201c": '"',
    "\u201d": '"',  # left / right double quotation mark
    "\u201e": '"',
    "\u201f": '"',  # double low-9 / high-reversed-9
    # Dashes → hyphen (1:1 substitution)
    "\u2014": "-",  # em dash
    "\u2013": "-",  # en dash
    "\u2011": "-",  # non-breaking hyphen
    # Non-breaking / special spaces → regular space (1:1 substitution)
    "\u00a0": " ",  # non-breaking space (NBSP)
    "\u2007": " ",  # figure space
    "\u2009": " ",  # thin space
    "\u200a": " ",  # hair space
    "\u202f": " ",  # narrow no-break space
    # Invisible characters → removed (empty string)
    # These render as nothing; queries must not include them.
    "\u00ad": "",  # soft hyphen (line-break hint)
    "\u200b": "",  # zero-width space
    "\u200c": "",  # zero-width non-joiner
    "\u200d": "",  # zero-width joiner
    "\u2060": "",  # word joiner
    "\ufeff": "",  # BOM / zero-width no-break space
}


def _pre_normalize(text: str) -> str:
    """Replace/remove typographic characters.  For context strings (no idx needed)."""
    return "".join(_PRENORM_MAP.get(ch, ch) for ch in text)


def _prenorm_with_idx(text: str) -> tuple[str, list[int]]:
    """Pre-normalize and return an index map back to the original string.

    ``prenorm_to_orig[i]`` is the index in *text* of the character that
    produced position *i* in the returned pre-normalized string.  Characters
    that map to the empty string are dropped and do not appear in the map.
    """
    result: list[str] = []
    prenorm_to_orig: list[int] = []
    for i, ch in enumerate(text):
        replacement = _PRENORM_MAP.get(ch, ch)
        for c in replacement:  # empty string → zero iterations (char dropped)
            result.append(c)
            prenorm_to_orig.append(i)
    return "".join(result), prenorm_to_orig


def _normalize_ws(text: str) -> tuple[str, list[int]]:
    """Collapse consecutive whitespace runs to a single space.

    Returns ``(norm_text, orig_idx)`` where ``orig_idx[i]`` is the position in
    *text* that corresponds to position *i* in *norm_text*.
    """
    result: list[str] = []
    orig_idx: list[int] = []
    in_space = False
    for i, ch in enumerate(text):
        if ch in " \t\r\n":
            if not in_space:
                result.append(" ")
                orig_idx.append(i)
            in_space = True
        else:
            result.append(ch)
            orig_idx.append(i)
            in_space = False
    return "".join(result), orig_idx


def _norm(text: str, *, ignore_case: bool = False) -> tuple[str, list[int]]:
    """Pre-normalize, whitespace-collapse, and optionally casefold.

    Returns ``(norm_text, orig_idx)`` where ``orig_idx[i]`` is the index in
    the *original* (un-normalized) *text* that corresponds to position *i* in
    *norm_text*.  The composition is safe even when invisible characters are
    removed by pre-normalization.
    """
    prenorm, prenorm_to_orig = _prenorm_with_idx(text)
    ws_norm, prenorm_idx = _normalize_ws(prenorm)
    # Compose: norm position i → prenorm position prenorm_idx[i] → orig position
    orig_idx = [prenorm_to_orig[j] for j in prenorm_idx]
    if ignore_case:
        folded = ws_norm.casefold()
        if len(folded) != len(ws_norm):
            # Every character in an expansion (ß → ss) maps to the same source slot.
            orig_idx = [
                idx for ch, idx in zip(ws_norm, orig_idx, strict=True) for _ in ch.casefold()
            ]
        ws_norm = folded
    return ws_norm, orig_idx


# ── Anchor search ─────────────────────────────────────────────────────────────


def _find_in_norm(
    norm_text: str,
    norm_find: str,
    norm_before: str,
    norm_after: str,
) -> list[tuple[int, int]]:
    """Return all ``(start, end)`` positions of *norm_find* in *norm_text* that
    satisfy context constraints."""
    results: list[tuple[int, int]] = []
    pos = 0
    flen = len(norm_find)
    while True:
        idx = norm_text.find(norm_find, pos)
        if idx == -1:
            break
        end = idx + flen
        # Two spaces that the text and its context share between them are one here.
        until = idx + norm_find.startswith(" ")
        since = end - norm_find.endswith(" ")
        before_ok = (not norm_before) or norm_before in norm_text[:until]
        after_ok = (not norm_after) or norm_after in norm_text[since:]
        if before_ok and after_ok:
            results.append((idx, end))
        pos = idx + 1
    return results


def _is_fixed(paragraph: ParagraphText, start: int, end: int) -> bool:
    """Whether characters *start* to *end* are all text an edit cannot change (a field's
    value, a content control)."""
    return all(c.fixed for c in paragraph.characters[start:end])


def _span(text: str, orig_idx: list[int], ns: int, ne: int) -> tuple[int, int]:
    """The characters that normalized positions *ns* to *ne* stand for."""
    end = orig_idx[ne - 1] + 1
    # A space the match ends on stands for the whole run of whitespace it collapsed.
    while text[end - 1 : end].isspace() and text[end : end + 1].isspace():
        end += 1
    return orig_idx[ns], end


def _resolve(
    para: etree._Element,
    find: str,
    context_before: str,
    context_after: str,
    *,
    ignore_case: bool = False,
    into: Sequence[tuple[Any, str]] = (),
) -> tuple[int, int, ParagraphText]:
    """Locate *find* in *para* using cascading context anchoring.

    Returns ``(start, end, paragraph)``: the characters of ``paragraph`` that matched.

    Strategies (tried in order):
      1. find + full context
      2. find + context_before only
      3. find + context_after only
      4. find alone — only if text is doc-globally unique

    Raises :class:`ValueError` if the text is not found or is ambiguous.
    """
    paragraph = read_paragraph(para, into)
    norm_text, orig_idx = _norm(paragraph.text, ignore_case=ignore_case)

    norm_find, _ = _norm(find, ignore_case=ignore_case)
    norm_before = _normalize_ws(_pre_normalize(context_before))[0]
    norm_after = _normalize_ws(_pre_normalize(context_after))[0]
    if ignore_case:
        norm_before = norm_before.casefold()
        norm_after = norm_after.casefold()

    if not norm_find:
        raise ValueError("find text is empty")

    match: tuple[int, int] | None = None

    def find_all(before: str, after: str) -> list[tuple[int, int]]:
        found = _find_in_norm(norm_text, norm_find, before, after)
        text = paragraph.text
        return [m for m in found if not _is_fixed(paragraph, *_span(text, orig_idx, *m))] or found

    # Strategy 1: full context
    if norm_before or norm_after:
        m = find_all(norm_before, norm_after)
        if len(m) == 1:
            match = m[0]

    # Strategy 2: context_before only
    if match is None and norm_before:
        m = find_all(norm_before, "")
        if len(m) == 1:
            match = m[0]

    # Strategy 3: context_after only
    if match is None and norm_after:
        m = find_all("", norm_after)
        if len(m) == 1:
            match = m[0]

    # Strategy 4: unique find
    if match is None:
        m = find_all("", "")
        if not m:
            raise ValueError(f"Text {find!r} not found in paragraph")
        if len(m) > 1:
            raise ValueError(
                f"Ambiguous: {find!r} found {len(m)} times in paragraph; "
                "provide context_before or context_after"
            )
        match = m[0]

    ns, ne = match
    # A match may not consume just part of one source character.
    if (ns and orig_idx[ns - 1] == orig_idx[ns]) or (
        ne < len(orig_idx) and orig_idx[ne - 1] == orig_idx[ne]
    ):
        raise ValueError("Match splits a case-folded character; provide the whole character")
    return *_span(paragraph.text, orig_idx, ns, ne), paragraph


# ── TracksMixin ───────────────────────────────────────────────────────────────


class TracksMixin:
    """Insert / delete / replace / accept / reject with tracked-changes markup."""

    def _write(
        self, para: etree._Element, paragraph: ParagraphText, changes: list[Change], author: str
    ) -> tuple[list[int], list[int]]:
        """Make the changes as *author*'s revisions, or directly when there is none; returns
        the ids of the deletions and of the insertions."""
        for change in changes:
            for c in paragraph.characters[change.start : change.end]:
                refuse_uncuttable(c.run)
        plan = self.plans.setdefault(para, Plan(paragraph, tracked=bool(author)))
        written = write(
            self._require("word/document.xml"), paragraph, changes, plan, author=author or None
        )
        self._mark("word/document.xml")
        deleted, inserted = ([int(e.get(f"{W}id")) for e in elements] for elements in written)
        return deleted, inserted

    def _paragraph(self, para_id: str) -> etree._Element:
        para = self._find_para(self._require("word/document.xml"), para_id)
        if para is None:
            raise ValueError(f"Paragraph '{para_id}' not found")
        return para

    def _into(self, para: etree._Element) -> Sequence[tuple[Any, str]]:
        return fields_into(self._require("word/document.xml")).get(para, ())

    # ── insert_text ─────────────────────────────────────────────────────────

    def insert_text(
        self,
        para_id: str,
        text: str,
        *,
        context_before: str,
        author: str = "Claude",
        context_after: str = "",
        ignore_case: bool = False,
        tracked: bool = True,
    ) -> dict:
        """Insert *text* immediately after the text matched by *context_before*
        (optionally disambiguated by *context_after*), in the formatting of the
        character it follows."""
        para = self._paragraph(para_id)
        _, end, paragraph = _resolve(
            para, context_before, "", context_after, ignore_case=ignore_case, into=self._into(para)
        )
        changes = [Change(end, end, line_breaks(text))] if text else []
        _, inserted = self._write(para, paragraph, changes, author if tracked else "")
        return {
            "change_id": inserted[0] if inserted else None,
            "type": "insertion",
            "author": author,
            "date": _now_iso(),
        }

    # ── delete_text ─────────────────────────────────────────────────────────

    def delete_text(
        self,
        para_id: str,
        text: str,
        *,
        author: str = "Claude",
        context_before: str = "",
        context_after: str = "",
        ignore_case: bool = False,
        tracked: bool = True,
    ) -> dict:
        """Mark *text* as deleted with ``<w:del>`` markup, or remove directly when tracked=False."""
        para = self._paragraph(para_id)
        start, end, paragraph = _resolve(
            para,
            text,
            context_before,
            context_after,
            ignore_case=ignore_case,
            into=self._into(para),
        )
        deleted, _ = self._write(
            para, paragraph, [Change(start, end, "")], author if tracked else ""
        )
        return {
            "change_id": deleted[0] if deleted else None,
            **({"change_ids": deleted} if len(deleted) > 1 else {}),
            "type": "deletion",
            "author": author,
            "date": _now_iso(),
        }

    # ── replace_text ────────────────────────────────────────────────────────

    def replace_text(
        self,
        para_id: str,
        *,
        find: str,
        replace: str,
        author: str = "Claude",
        context_before: str = "",
        context_after: str = "",
        ignore_case: bool = False,
        tracked: bool = True,
    ) -> dict:
        """Replace *find* with *replace*: only the words that differ change, as
        tracked changes (del + ins) or directly."""
        para = self._paragraph(para_id)
        start, end, paragraph = _resolve(
            para,
            find,
            context_before,
            context_after,
            ignore_case=ignore_case,
            into=self._into(para),
        )
        changes = changed_words(paragraph, start, end, find, replace, ignore_case=ignore_case)
        if tracked:
            changes = joined(paragraph, changes)
        deleted, inserted = self._write(para, paragraph, changes, author if tracked else "")
        several = len(deleted) > 1 or len(inserted) > 1
        return {
            "del_id": deleted[0] if deleted else None,
            "ins_id": inserted[0] if inserted else None,
            **({"change_ids": sorted(deleted + inserted)} if several else {}),
            "type": "replacement",
            "author": author,
            "date": _now_iso(),
        }

    # ── Accept / Reject ──────────────────────────────────────────────────────

    def _matches_author(self, el: etree._Element, author: str | None) -> bool:
        if author is None:
            return True
        return el.get(f"{W}author") == author

    def accept_changes(self, *, author: str | None = None) -> dict:
        """Accept tracked changes: keep insertions, remove deletions."""
        doc = self._require("word/document.xml")
        count = 0

        for ins in list(doc.iter(f"{W}ins")):
            if not self._matches_author(ins, author):
                continue
            parent = ins.getparent()
            idx = list(parent).index(ins)
            for child in list(ins):
                ins.remove(child)
                parent.insert(idx, child)
                idx += 1
            parent.remove(ins)
            count += 1

        for del_el in list(doc.iter(f"{W}del")):
            if not self._matches_author(del_el, author):
                continue
            del_el.getparent().remove(del_el)
            count += 1

        if count > 0:
            self._mark("word/document.xml")
        return {"accepted": count, "scope": "by_author" if author else "all"}

    def reject_changes(self, *, author: str | None = None) -> dict:
        """Reject tracked changes: remove insertions, restore deletions."""
        doc = self._require("word/document.xml")
        count = 0

        for ins in list(doc.iter(f"{W}ins")):
            if not self._matches_author(ins, author):
                continue
            ins.getparent().remove(ins)
            count += 1

        for del_el in list(doc.iter(f"{W}del")):
            if not self._matches_author(del_el, author):
                continue
            parent = del_el.getparent()
            idx = list(parent).index(del_el)
            for child in list(del_el):
                for dt in child.findall(f"{W}delText"):
                    dt.tag = f"{W}t"
                del_el.remove(child)
                parent.insert(idx, child)
                idx += 1
            parent.remove(del_el)
            count += 1

        if count > 0:
            self._mark("word/document.xml")
        return {"rejected": count, "scope": "by_author" if author else "all"}

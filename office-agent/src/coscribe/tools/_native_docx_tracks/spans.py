"""Changing the text of a Word paragraph, found through the shared character map
(`coscribe_docx.read_paragraph`), and checking the saved paragraph against what was asked.

Nothing around a change is rebuilt. A direct edit works inside the runs, and a tracked one only
cuts a run in two, so a picture, a tab or a field beside the text keeps its own element, and
rejecting the change brings back what was there.
"""

from __future__ import annotations

import difflib
import re
from collections.abc import Iterator, Sequence
from copy import deepcopy
from functools import cache
from typing import Any, NamedTuple

from coscribe_docx import Character, ParagraphText, read_paragraph
from lxml import etree

from ._constants import W, _next_markup_id, _now_iso, _preserve

_SEPARATORS = re.compile(r"([\n\t])")


class Change(NamedTuple):
    """Characters `start` to `end` give way to `text`. Text put in where nothing goes away
    stands before character `end`, or after the one before it when `after`."""

    start: int
    end: int
    text: str
    after: bool = True


def line_breaks(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


# ── What a request changes ────────────────────────────────────────────────────


def _letters(word: str) -> str:
    return "".join(filter(str.isalpha, word))


def changed_words(
    paragraph: ParagraphText, start: int, end: int, old: str, new: str
) -> list[Change]:
    """The words that turning `old`, matched at characters `start` to `end`, into `new` changes.
    The document may space, quote or dash differently from `old`, and keeps doing so where the
    request changes nothing: a tab the caller typed as a space is not replaced by one."""
    found = paragraph.text[start:end]
    # A native hyphen stays when only the number beside it changes.
    boundary = r"(\s+|[-\u2011\u2013\u2014])" if "\u2011" in found else r"(\s+)"

    def words(text: str) -> list[str]:
        return [word for word in re.split(boundary, line_breaks(text)) if word]

    has, asked, wanted = words(found), words(old), words(new)
    if len(asked) != len(has):
        asked = has
    else:
        # A search that ignores case still writes the new text as it was given.
        asked = [a if _letters(a) == _letters(h) else h for h, a in zip(has, asked, strict=True)]
    starts = [start]
    for word in has:
        starts.append(starts[-1] + len(word))
    matcher = difflib.SequenceMatcher(None, asked, wanted, autojunk=False)
    changes = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            continue
        first, last = starts[i1], starts[i2]
        changes.append(Change(first, last, "".join(wanted[j1:j2]), _follows(paragraph, last, end)))
    return changes


def _follows(paragraph: ParagraphText, at: int, end: int) -> bool:
    """Whether text put in at `at` belongs to the character before it. It goes with the one
    after it in the same request, unless only that one is inside a link or the like."""
    if at >= end:
        return True
    parents = [paragraph.characters[i].run.getparent().tag for i in (at - 1, at) if i >= 0]
    return len(parents) == 2 and parents[0] == f"{W}p" != parents[1]


def joined(paragraph: ParagraphText, changes: list[Change]) -> list[Change]:
    """Neighbouring changes as one where only text in the same formatting stands between, so a
    reviewer gets one revision and not one for every word."""
    out: list[Change] = []
    for change in changes:
        if out:
            last = out[-1]
            span = paragraph.characters[last.start : change.end]
            looks = {(c.run.getparent(), _look(c.run), c.offset is None) for c in span}
            objects = any(last.start < o.at < change.end for o in paragraph.objects)
            if len(looks) == 1 and span[0].offset is not None and not objects:
                between = paragraph.text[last.end : change.start]
                text = last.text + between + change.text
                out[-1] = Change(last.start, change.end, text, last.after)
                continue
        out.append(change)
    return out


# ── What can be changed ───────────────────────────────────────────────────────


def _refuse_unreadable(paragraph: ParagraphText, change: Change, *, pictures: bool) -> None:
    fixed = [c for c in paragraph.characters[change.start : change.end] if c.fixed]
    if fixed:
        words = "".join(c.text for c in fixed if c.holder is fixed[0].holder)
        raise ValueError(
            f"{words!r} is in {fixed[0].fixed}, which a text edit does not change; "
            "edit only the text beside it"
        )
    for o in paragraph.objects:
        if change.start < o.at < change.end and not (o.mark or (pictures and o.picture)):
            raise ValueError(
                "Cannot edit across non-text content (a picture, a field or a formula): edit "
                "the text on each side of it on its own"
            )


def refuse_uncuttable(run: Any) -> None:
    others = {child.tag for child in run} - {
        f"{W}{name}" for name in ("rPr", "t", "lastRenderedPageBreak")
    }
    if others & {f"{W}{name}" for name in ("fldChar", "instrText", "delInstrText")}:
        raise ValueError("Cannot split a run that holds a field or other non-text marks")
    if others and run.find(f"{W}rPr/{W}rPrChange") is not None:
        raise ValueError("Cannot split a run with non-text content and pending formatting changes")


# ── Cutting runs ──────────────────────────────────────────────────────────────


def _cut(run: Any, element: Any) -> tuple[Any, Any]:
    """The run up to its child `element`, and the run from there on. Either is None when
    nothing would be in it."""
    properties = run.find(f"{W}rPr")
    if element is None:
        return run, None
    if all(child is properties for child in element.itersiblings(preceding=True)):
        return None, run
    second = run.makeelement(run.tag, dict(run.attrib))
    if properties is not None:
        second.append(deepcopy(properties))
    second.extend([element, *element.itersiblings()])
    run.addnext(second)
    return run, second


def _cut_before(c: Character) -> tuple[Any, Any]:
    element = c.element
    if c.offset:
        rest = element.makeelement(element.tag, {})
        _preserve(rest, element.text[c.offset :])
        _preserve(element, element.text[: c.offset])
        element.addnext(rest)
        element = rest
    return _cut(c.run, element)


def _cut_after(c: Character) -> tuple[Any, Any]:
    if c.offset is not None and c.offset + 1 < len(c.element.text):
        rest = c.element.makeelement(c.element.tag, {})
        _preserve(rest, c.element.text[c.offset + 1 :])
        _preserve(c.element, c.element.text[: c.offset + 1])
        c.element.addnext(rest)
    return _cut(c.run, c.element.getnext())


def own_runs(characters: Sequence[Character]) -> list[Any]:
    """The runs of these characters, cut so that they hold nothing before the first and
    nothing after the last."""
    groups: list[list[Character]] = []
    for c in characters:
        if not groups or groups[-1][0].run is not c.run:
            groups.append([])
        groups[-1].append(c)
    for run in {group[0].run for group in groups}:
        refuse_uncuttable(run)
    runs = []
    for group in groups:
        _cut_after(group[-1])
        runs.append(_cut_before(group[0])[1])
    return runs


# ── Writing ───────────────────────────────────────────────────────────────────


def _text_elements(text: str) -> list[Any]:
    """Word shows a line break or a tab inside `w:t` as a space."""
    elements = []
    for piece in filter(None, _SEPARATORS.split(text)):
        name = {"\t": "tab", "\n": "br"}.get(piece, "t")
        elements.append(etree.Element(f"{W}{name}"))
        if name == "t":
            _preserve(elements[-1], piece)
    return elements


def _look(run: Any) -> bytes:
    """The formatting text added beside this run takes on. Whoever is still to approve a
    formatting change was not asked about that text."""
    properties = run.find(f"{W}rPr")
    if properties is None:
        return b""
    properties = deepcopy(properties)
    for pending in properties.findall(f"{W}rPrChange"):
        properties.remove(pending)
    return _canonical(properties) if len(properties) else b""


def _new_run(text: str, like: Any) -> Any:
    run = etree.Element(f"{W}r")
    if look := _look(like):
        run.append(etree.fromstring(look))
    run.extend(_text_elements(text))
    return run


def _revision(doc: Any, name: str, author: str) -> Any:
    element = etree.Element(f"{W}{name}")
    element.set(f"{W}id", str(_next_markup_id(doc)))
    element.set(f"{W}author", author)
    element.set(f"{W}date", _now_iso())
    return element


def _place(beside: Any, new: Any, *, after: bool, tracked: bool) -> None:
    """Put `new` next to `beside`. A revision inside another person's pending insertion parts
    that one, so accepting or rejecting either leaves the other as it was."""
    pending = beside.getparent()
    if not tracked or pending.tag != f"{W}ins":
        if tracked and any(a.tag == f"{W}ins" for a in beside.iterancestors()):
            raise ValueError(
                "Cannot insert text into a link inside an existing w:ins; accept or reject the "
                "insertion first"
            )
        (beside.addnext if after else beside.addprevious)(new)
        return
    rest = list(beside.itersiblings())
    if not after:
        rest.insert(0, beside)
    if len(rest) == len(pending):
        pending.addprevious(new)
        return
    if rest:
        # The halves are one change and keep one id.
        second = pending.makeelement(pending.tag, dict(pending.attrib))
        second.extend(rest)
        pending.addnext(second)
    pending.addnext(new)


def _outside(paragraph: ParagraphText, at: int, *, after: bool) -> Any:
    """The element to stand beside when character `at` is at the edge of something new text
    cannot be a part of; None when it can stand right beside the character."""
    c = paragraph.characters[at]
    beyond = at + 1 if after else at - 1
    inside = 0 <= beyond < len(paragraph.characters)
    neighbour = paragraph.characters[beyond] if inside else None
    if c.holder is not None:
        if neighbour is not None and neighbour.holder is c.holder:
            raise ValueError(f"Cannot insert text inside {c.fixed}; choose a place beside it")
        return c.holder
    if c.field is not None and neighbour is not None and neighbour.field is c.field:
        if c.fixed and neighbour.fixed:
            raise ValueError(f"Cannot insert text inside {c.fixed}; choose a place beside it")
        return None
    if c.field is None:
        return None
    # Word writes a field's value again, so the new text goes outside the field's own marks.
    begins_here = any(o.element is c.field for o in paragraph.objects)
    mark = paragraph.field_ends.get(c.field) if after else c.field if begins_here else None
    if mark is None:
        if c.fixed:
            raise ValueError(f"Cannot insert text inside {c.fixed}; choose a place beside it")
        return None
    before, rest = _cut(mark.getparent(), mark.getnext() if after else mark)
    return before if after else rest


def _put(doc: Any, paragraph: ParagraphText, change: Change, *, author: str | None) -> Any:
    """Insert the change's text where no text goes away. Returns the revision, if it is one."""
    at = change.start - 1 if change.after else change.start
    c = paragraph.characters[at]
    beside = _outside(paragraph, at, after=change.after)
    if beside is None and author is None:
        _rewrite([], c, change)
        return None
    new = _new_run(change.text, c.run)
    if author is not None:
        revision = _revision(doc, "ins", author)
        revision.append(new)
        new = revision
    if beside is None:
        refuse_uncuttable(c.run)
        beside = _cut_after(c)[0] if change.after else _cut_before(c)[1]
    _place(beside, new, after=change.after, tracked=author is not None)
    return new if author is not None else None


def _rewrite(gone: Sequence[Character], beside: Character, change: Change) -> None:
    """The direct edit, inside the runs. The text goes to the place of `beside`, or next to it
    when that one stays."""
    dropped: dict[Any, set[int]] = {}
    for c in gone:
        if c.offset is not None:
            dropped.setdefault(c.element, set()).add(c.offset)
    new = _text_elements(change.text)
    if new and beside.offset is None:
        at = beside.element
        for element in new if not change.after and not gone else reversed(new):
            (at.addprevious if not change.after and not gone else at.addnext)(element)
    elif new:
        cut = beside.offset + (1 if change.after and not gone else 0)
        text, lost = beside.element.text, dropped.pop(beside.element, set())
        left = "".join(ch for i, ch in enumerate(text[:cut]) if i not in lost)
        right = "".join(ch for i, ch in enumerate(text[cut:], cut) if i not in lost)
        if new[0].tag == f"{W}t":
            left += new.pop(0).text
        if new and new[-1].tag == f"{W}t":
            right = new.pop().text + right
        if right and new:
            new.append(etree.Element(f"{W}t"))
            _preserve(new[-1], right)
            right = ""
        _preserve(beside.element, left + right)
        for element in reversed(new):
            beside.element.addnext(element)
    for element, lost in dropped.items():
        _preserve(element, "".join(ch for i, ch in enumerate(element.text) if i not in lost))
    for c in gone:
        if c.offset is None:
            c.element.getparent().remove(c.element)
    for run in {c.run for c in gone}:
        for element in run.findall(f"{W}t"):
            if not element.text:
                run.remove(element)
        if all(child.tag == f"{W}rPr" for child in run):
            run.getparent().remove(run)


def _delete(doc: Any, gone: Sequence[Character], author: str) -> list[Any]:
    if any(c.revision is not None for c in gone):
        raise ValueError(
            "Cannot delete text inside an existing w:ins; accept or reject the insertion first"
        )
    deletions: list[Any] = []
    for run in own_runs(gone):
        # A bookmark or comment mark in between stays outside, where accepting the deletion
        # does not remove it.
        if not deletions or deletions[-1].getnext() is not run:
            deletion = _revision(doc, "del", author)
            run.addprevious(deletion)
            deletions.append(deletion)
        deletions[-1].append(run)
        for text in run.findall(f"{W}t"):
            text.tag = f"{W}delText"
    return deletions


def write(
    doc: Any,
    paragraph: ParagraphText,
    changes: Sequence[Change],
    plan: Plan,
    *,
    author: str | None = None,
    pictures: bool = False,
) -> tuple[list[Any], list[Any]]:
    """Make the changes, directly or with an `author` as revisions, and return the deletions
    and the insertions. With `pictures`, one inside a changed stretch stays where it is."""
    for change in changes:
        _refuse_unreadable(paragraph, change, pictures=pictures)
    deleted: list[Any] = []
    inserted: list[Any] = []
    # From the last back, so no change moves the characters of one still to come.
    for change in reversed(changes):
        gone = paragraph.characters[change.start : change.end]
        # Text goes into the first text it replaces, not into a tab before that.
        place = next((i for i, c in enumerate(gone) if c.offset is not None), 0)
        plan.record(change, change.start + (place if gone else -1 if change.after else 0))
        if not gone:
            if (new := _put(doc, paragraph, change, author=author)) is not None:
                inserted.insert(0, new)
        elif author is None:
            _rewrite(gone, gone[place], change)
        else:
            like = gone[place].run
            deletions = _delete(doc, gone, author)
            deleted[:0] = deletions
            if change.text:
                new = _revision(doc, "ins", author)
                new.append(_new_run(change.text, like))
                deletions[0].addnext(new)
                inserted.insert(0, new)
    return deleted, inserted


# ── Checking what was saved ───────────────────────────────────────────────────


class _Expected(NamedTuple):
    text: str
    origin: int | None  # the character of the original paragraph this is
    like: int  # the original character whose formatting it has


class Plan:
    """What the paragraph has to say after the edits, from the requests alone."""

    def __init__(self, paragraph: ParagraphText, *, tracked: bool) -> None:
        self.tracked = tracked
        self.expected = [_Expected(c.text, i, i) for i, c in enumerate(paragraph.characters)]

    def record(self, change: Change, like_at: int) -> None:
        like = self.expected[like_at].like
        self.expected[change.start : change.end] = [_Expected(ch, None, like) for ch in change.text]

    def check(self, original: Any, saved: Any) -> str:
        """What is wrong with the saved paragraph, or an empty string."""
        known = {(e.tag, e.get(f"{W}id")) for e in original.iter(f"{W}ins", f"{W}del")}
        mine = [
            e for e in saved.iter(f"{W}ins", f"{W}del") if (e.tag, e.get(f"{W}id")) not in known
        ]
        if mine and not self.tracked:
            return "a direct edit left tracked changes"
        before = paragraph_items(original)
        if self.tracked and paragraph_items(_settled(saved, mine, accept=False)) != before:
            return "rejecting the change does not bring the original back"
        after = paragraph_items(_settled(saved, mine, accept=True))
        text = "".join(item.text for item in after)
        if text != "".join(e.text for e in self.expected):
            return "its text is not what was asked for"
        kept = {e.origin for e in self.expected}
        letters = iter(range(len(before)))
        still = [item for item in before if not item.text or next(letters) in kept]
        expected = iter(self.expected)
        stayed = []
        looks = [item.look for item in before if item.text]
        for item in after:
            wanted = next(expected) if item.text else None
            if wanted is None or wanted.origin is not None:
                stayed.append(item)
            elif item.look != looks[wanted.like]:
                return "the new text does not have the formatting of the text it joins"
        if stayed != still:
            return "content beside the changed text is not the same"
        return ""


class _Item(NamedTuple):
    text: str  # empty for anything but a character
    look: bytes
    markup: Any


def _canonical(element: Any) -> bytes:
    return bytes(etree.tostring(element, method="c14n", exclusive=True, with_tail=False))


def paragraph_items(paragraph: Any, *, without: Sequence[Any] = ()) -> list[_Item]:
    """Everything in the paragraph in order, each with the formatting, link, revision or other
    wrapper it is in. How the text is divided into runs is not a part of it."""

    @cache
    def around(element: Any) -> tuple[Any, ...]:
        out: list[Any] = []
        for a in element.iterancestors():
            if a is paragraph:
                break
            inner = a.find(f"{W}rPr") if a.tag == f"{W}r" else a.find(f"{W}sdtPr")
            out.append(
                (a.tag, *sorted(a.attrib.items()), b"" if inner is None else _canonical(inner))
            )
        return tuple(out)

    def merged() -> Iterator[_Item]:
        read = read_paragraph(paragraph)
        objects = iter([*(o for o in read.objects if o.element not in without), None])
        following = next(objects)
        for i in range(len(read.characters) + 1):
            while following is not None and following.at == i:
                yield _Item("", b"", (_canonical(following.element), around(following.element)))
                following = next(objects)
            if i < len(read.characters):
                c = read.characters[i]
                symbol = _canonical(c.element) if c.offset is None else b""
                yield _Item(c.text, look(c.run), (symbol, around(c.element)))

    look = cache(_look)
    properties = paragraph.find(f"{W}pPr")
    own = {k: v for k, v in paragraph.attrib.items() if not k.endswith("}paraId")}
    head = _Item("", b"", (own, b"" if properties is None else _canonical(properties)))
    return [head, *merged()]


def _settled(paragraph: Any, revisions: Sequence[Any], *, accept: bool) -> Any:
    """A copy of the paragraph with these revisions accepted or rejected."""
    copied = deepcopy(paragraph)
    chosen = [
        new for old, new in zip(paragraph.iter(), copied.iter(), strict=True) if old in revisions
    ]
    for element in chosen:
        if (element.tag == f"{W}ins") == accept:
            for child in list(element):
                for text in child.iter(f"{W}delText"):
                    text.tag = f"{W}t"
                element.addprevious(child)
        element.getparent().remove(element)
    return copied

"""Every tracked change in a Word file, and accepting or rejecting it (decision 0014).

One reader for the review tools, CheckDocument and the Accept and Reject tools, so none can miss
what another reports: insertions and deletions of text, of table rows and of paragraph ends, in
the body and in every header, footer and note. What cannot be settled here is named, never
counted as done."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Iterator
from pathlib import PurePosixPath
from typing import Any, NamedTuple

from coscribe_docx.package import MC_NS, Package, W
from lxml import etree

TEXT, ROW, MARK = "text", "table row", "paragraph end"
# Every other revision WordprocessingML marks, by what a reader would call it.
OTHER_CHANGES = {
    **dict.fromkeys(("moveFrom", "moveTo"), "moved text"),
    **dict.fromkeys(("rPrChange", "pPrChange", "sectPrChange", "numberingChange"), "formatting"),
    **dict.fromkeys(("tblPrChange", "tblPrExChange", "trPrChange", "tcPrChange"), "formatting"),
    **dict.fromkeys(("tblGridChange", "cellIns", "cellDel", "cellMerge"), "table columns"),
}
_CHANGES = (f"{W}ins", f"{W}del")
_ALL_CHANGES = (*_CHANGES, *(f"{W}{tag}" for tag in OTHER_CHANGES))
_MOVES = (f"{W}moveFrom", f"{W}moveTo")
_PLACES = (f"{W}p", f"{W}tr")
_RANGES = ("bookmark", "commentRange", "perm", "moveFromRange", "moveToRange")
_RANGE_MARKS = {f"{W}{kind}{end}" for kind in _RANGES for end in ("Start", "End")}
_REFERENCE = f"{W}commentReference"
# What means nothing once the text inside it is gone.
_SHELLS = {f"{W}{name}" for name in ("hyperlink", "smartTag", "fldSimple", "ins", "del")}


class Revision(NamedTuple):
    part: str
    """The header, footer or note part it is in, such as `header1`; empty for the body."""
    element: Any
    of: str
    original: Any = None
    """The same change in the text box itself, for one in the older drawing beside it."""

    @property
    def id(self) -> str:
        named = self.element if self.original is None else self.original
        own = named.get(f"{W}id", "")
        return f"{self.part}:{own}" if self.part else own

    @property
    def kind(self) -> str:
        return "insert" if self.element.tag == f"{W}ins" else "delete"

    @property
    def author(self) -> str:
        return str(self.element.get(f"{W}author", ""))

    @property
    def text(self) -> str:
        holder = self.element
        for _ in range({TEXT: 0, ROW: 2, MARK: 3}[self.of]):
            holder = holder.getparent()
        return own_text(holder)


def own_text(element: Any) -> str:
    """The text in it, deleted text too."""
    return "".join(t.text or "" for t in element.iter(f"{W}t", f"{W}delText"))


def _what(element: Any) -> str:
    parent = element.getparent()
    if parent.tag == f"{W}trPr":
        return ROW
    if parent.tag == f"{W}rPr" and parent.getparent().tag == f"{W}pPr":
        return MARK
    # A list number or an equation's own settings can be marked too.
    return "" if parent.tag.endswith(("}rPr", "}numPr", "}ctrlPr")) else TEXT


def _originals(root: Any) -> dict[Any, Any]:
    """Word writes a text box twice, the second time as an older drawing. The changes of that one,
    each with the same change in the first. Where the two do not hold the same changes in the
    same paragraphs, none is taken for a copy."""

    def signed(both: Any, name: str) -> list[tuple[tuple[Any, ...], Any]]:
        nodes = list(both.iterfind(f"{{{MC_NS}}}{name}//*"))
        places = {n: i for i, n in enumerate(n for n in nodes if n.tag in _PLACES)}
        return [
            ((places.get(around), e.tag, _what(e), e.get(f"{W}author"), own_text(e)), e)
            for e in nodes
            if e.tag in _ALL_CHANGES and e not in found
            for around in [next(e.iterancestors(*_PLACES), None)]
        ]

    found: dict[Any, Any] = {}
    # From the innermost: a drawing can hold another one.
    for both in reversed(list(root.iter(f"{{{MC_NS}}}AlternateContent"))):
        first, second = signed(both, "Choice"), signed(both, "Fallback")
        if [sign for sign, _ in first] == [sign for sign, _ in second]:
            found.update({e: own for (_, own), (_, e) in zip(first, second, strict=True)})
    return found


def _label(package: Package, name: str) -> str:
    return "" if name == package.main else PurePosixPath(name).stem


def revisions(package: Package) -> list[Revision]:
    """The insertions and deletions in document order, the body first."""
    return [
        Revision(_label(package, name), element, what, originals.get(element))
        for name, root in package.stories()
        for originals in [_originals(root)]
        for element in root.iter(*_CHANGES)
        if (what := _what(element))
    ]


def other_changes(package: Package, author: str = "") -> Counter[tuple[str, str]]:
    """The tracked changes only Word can settle, counted by part and what they are."""
    found: Counter[tuple[str, str]] = Counter()
    for name, root in package.stories():
        originals = _originals(root)
        for element in root.iter(*_ALL_CHANGES):
            if element in originals or author not in ("", element.get(f"{W}author")):
                continue
            what = OTHER_CHANGES.get(element.tag[len(W) :])
            if what is None and not _what(element):
                what = "formatting"
            if what:
                found[_label(package, name), what] += 1
    return found


def _is_reference(node: Any) -> bool:
    """A run that only holds the mark a comment is drawn at."""
    held = [child for child in node if child.tag != f"{W}rPr"]
    return node.tag == f"{W}r" and bool(held) and all(c.tag == _REFERENCE for c in held)


def _split_ranges(element: Any) -> list[Any]:
    """The bookmark ends and the like in it whose other end is outside."""
    marks = [mark for mark in element.iter(*_RANGE_MARKS)]
    keys = [(m.tag.removesuffix("Start").removesuffix("End"), m.get(f"{W}id")) for m in marks]
    count = Counter(keys)
    return [mark for mark, key in zip(marks, keys, strict=True) if count[key] == 1]


def _keep_marks(element: Any) -> None:
    """Move out of text being removed what other things point at: a comment's place, and one
    end of a bookmark whose other end stays."""
    split = _split_ranges(element)
    comments = (f"{W}commentRangeStart", f"{W}commentRangeEnd")
    for mark in list(element.iter(*_RANGE_MARKS, _REFERENCE)):
        if mark.tag == _REFERENCE:
            run = mark.getparent()
            if run.tag != f"{W}r":
                continue
            kept = etree.Element(f"{W}r")
            if (look := run.find(f"{W}rPr")) is not None:
                kept.append(etree.fromstring(etree.tostring(look)))
            kept.append(mark)
            mark = kept
        elif mark.tag not in comments and mark not in split:
            continue
        element.addprevious(mark)


def _drop(element: Any) -> list[Any]:
    """Remove it and what stands empty without it. Returns what went."""
    parent = element.getparent()
    parent.remove(element)
    if parent.tag in _SHELLS and not len(parent) and parent.getparent() is not None:
        return [element, *_drop(parent)]
    return [element]


def _drop_mark(element: Any) -> None:
    """Remove the mark on a row or a paragraph end, and the settings it leaves empty."""
    while not len(element) and element.getparent() is not None:
        parent = element.getparent()
        if element.tag not in (*_CHANGES, f"{W}rPr", f"{W}pPr", f"{W}trPr"):
            return
        parent.remove(element)
        element = parent


def _unwrap(element: Any) -> None:
    # An insertion can hold another person's deletion, whose text stays deleted.
    kinds = (f"{W}delText", f"{W}delInstrText") if element.tag == f"{W}del" else ()
    for deleted in element.iter(*kinds) if kinds else ():
        deleted.tag = f"{W}t" if deleted.tag == f"{W}delText" else f"{W}instrText"
    for child in list(element):
        element.addprevious(child)
    _drop(element)


def _merged_below(row: Any) -> bool:
    """Whether a cell that begins in this row goes on in the next one."""

    def merges(tr: Any) -> Iterator[Any]:
        return (m for cell in tr.findall(f"{W}tc") for m in cell.findall(f"{W}tcPr/{W}vMerge"))

    below = next(row.itersiblings(f"{W}tr"), None)
    return (
        below is not None
        and any(m.get(f"{W}val") == "restart" for m in merges(row))
        and any(m.get(f"{W}val", "continue") == "continue" for m in merges(below))
    )


def _properties(paragraph: Any) -> list[bytes]:
    own = paragraph.find(f"{W}pPr")
    # A section break belongs to the end that stays.
    skipped = (f"{W}rPr", f"{W}pPrChange", f"{W}sectPr")
    kept = [child for child in own if child.tag not in skipped] if own is not None else []
    return [etree.tostring(child, method="c14n", exclusive=True, with_tail=False) for child in kept]


class _Settling:
    """One accept or reject of some of a file's changes."""

    def __init__(self, chosen: Iterable[Revision], accept: bool, whose: str | None) -> None:
        self.accept = accept
        self.whose = whose
        self.chosen = list(chosen)
        self.todo = {revision.element for revision in self.chosen}
        self.left: list[tuple[Revision, str]] = []
        self.emptied: set[Any] = set()

    def run(self, root: Any) -> None:
        mine = [r for r in self.chosen if root in r.element.iterancestors()]
        expected = self._expected(root, mine)
        others = [e for e in root.iter(*_ALL_CHANGES) if not self._decided(e)]
        # From the inside out, and rows from the last: a removed row or an inner change must not
        # take along one that is still to be settled.
        for revision in reversed([r for r in mine if r.of == TEXT]):
            self._settle(revision, self._text)
        for revision in reversed([r for r in mine if r.of == ROW]):
            self._settle(revision, self._row)
        for revision in [r for r in mine if r.of == MARK]:
            if root in revision.element.iterancestors():
                self._settle(revision, self._end)
        left = {revision.element for revision, _ in self.left}
        # An insertion whose whole text someone else deleted ends with that text.
        lost = [e for e in others if root not in e.iterancestors() and e not in self.emptied]
        if lost or [leaf for leaf, inside in expected if not inside - left] != self._leaves(root):
            raise ValueError("settling these changes would lose or reorder other content")

    def _wanted(self, revision: Revision) -> bool:
        return (revision.kind == "insert") == self.accept

    @staticmethod
    def _leaves(root: Any) -> list[Any]:
        """What the runs hold: text, breaks, pictures, notes."""
        return [
            node
            for node in root.iter(etree.Element)
            if (parent := node.getparent()) is not None
            and parent.tag.endswith("}r")
            and not node.tag.endswith("}rPr")
            and node.tag != _REFERENCE
        ]

    def _expected(self, root: Any, mine: list[Revision]) -> list[tuple[Any, set[Any]]]:
        """Each piece of content with the changes that would remove it, read before any is made."""
        removed: dict[Any, set[Any]] = {}
        for revision in mine:
            if revision.of != MARK and not self._wanted(revision):
                holder = revision.element
                if revision.of == ROW:
                    holder = holder.getparent().getparent()
                removed.setdefault(holder, set()).add(revision.element)
        return [
            (leaf, {e for a in leaf.iterancestors() if a in removed for e in removed[a]})
            for leaf in self._leaves(root)
        ]

    def _settle(self, revision: Revision, how: Any) -> None:
        if (why := how(revision)) is not None:
            self.left.append((revision, why))
            self.todo.discard(revision.element)

    def _holds_others(self, element: Any, own: Any) -> bool:
        """Whether removing it would also remove a change nobody decided on."""
        return any(e is not own and not self._decided(e) for e in element.iter(*_ALL_CHANGES))

    def _decided(self, change: Any) -> bool:
        """Whether it may go with what it stands on. New formatting may where all changes of its
        author are settled; text that moved also stands somewhere else."""
        if change in self.todo:
            return True
        if change.tag in _CHANGES or change.tag in _MOVES or self.whose is None:
            return False
        return self.whose in ("", change.get(f"{W}author"))

    def _text(self, revision: Revision) -> str | None:
        element = revision.element
        if element.getparent() is None:
            return None
        if self._wanted(revision):
            _unwrap(element)
        elif self._holds_others(element, element):
            return "another change stands inside it"
        else:
            _keep_marks(element)
            self.emptied.update(_drop(element))
        return None

    def _row(self, revision: Revision) -> str | None:
        row = revision.element.getparent().getparent()
        table = row.getparent()
        if table is None:
            return None
        if self._wanted(revision):
            _drop_mark(revision.element)
            return None
        rows = (r for r in table.iter(f"{W}tr") if r is not row)
        # The last one takes the table with it.
        stays = any(row not in other.iterancestors() for other in rows)
        if self._holds_others(row if stays else table, revision.element):
            return "another change stands inside it"
        if next(row.iter(_REFERENCE, f"{W}commentRangeStart"), None) is not None:
            return "a comment stands in it"
        if _split_ranges(row):
            return "a bookmark begins or ends in it"
        if table.tag != f"{W}tbl" or _merged_below(row):
            return "a cell in it is merged with the row below"
        table.remove(row)
        if next(table.iter(f"{W}tr"), None) is None:
            for mark in table.findall("*"):
                if mark.tag in _RANGE_MARKS:
                    table.addprevious(mark)
            table.getparent().remove(table)
        return None

    def _end(self, revision: Revision) -> str | None:
        if self._wanted(revision):
            _drop_mark(revision.element)
            return None
        own = revision.element.getparent().getparent()
        paragraph = own.getparent()
        if own.find(f"{W}sectPr") is not None:
            return "a section break stands at it"
        if self._holds_others(own, revision.element):
            return "another change stands at the same place"
        rest = [n for n in paragraph if n is not own and n.tag != f"{W}proofErr"]
        marks = [n for n in rest if n.tag in _RANGE_MARKS or _is_reference(n)]
        below = [n for n in paragraph.itersiblings() if n.tag != f"{W}sectPr"]
        following = next((n for n in below if n.tag not in _RANGE_MARKS), None)
        empty = len(marks) == len(rest)
        if following is None:
            if not empty:
                return "no paragraph follows that it could join"
            # The last paragraph has to stay, as an empty one.
            _drop_mark(revision.element)
            return None
        if rest and (following.tag != f"{W}p" or following is not below[0]):
            return "what follows is not a paragraph it could join"
        if not empty and _properties(paragraph) != _properties(following):
            return "the next paragraph has another format"
        if not rest and following.tag == f"{W}tbl":
            above = paragraph.getprevious()
            if above is not None and above.tag == f"{W}tbl":
                return "it keeps two tables apart"
        at = 1 if following.find(f"{W}pPr") is not None else 0
        following[at:at] = rest
        paragraph.getparent().remove(paragraph)
        return None


def settle(
    package: Package, chosen: list[Revision], accept: bool, *, whose: str | None = None
) -> tuple[int, list[tuple[Revision, str]]]:
    """Accept or reject these changes, which are all of the author `whose`, or of everyone for
    "". Returns how many were, and each that could not be with the reason: it stays in the file
    as it was."""
    settling = _Settling(chosen, accept, whose)
    for _, root in package.stories():
        settling.run(root)
    # A change is done only when both of its copies are.
    left = {}
    for revision, why in settling.left:
        key = revision.element if revision.original is None else revision.original
        if revision.original is None or key not in left:
            left[key] = revision, why
    return sum(r.original is None for r in chosen) - len(left), list(left.values())


def place(part: str) -> str:
    return f" in {part}" if part else ""


def not_settled(left: list[tuple[Revision, str]], others: Counter[tuple[str, str]]) -> list[str]:
    """What stays in the file, in words."""
    named = [
        f"{'inserted' if r.kind == 'insert' else 'deleted'} {r.of} {r.id} by {r.author}: {why}"
        for r, why in left
    ]
    return named + [
        f"{count} tracked change{'s' if count > 1 else ''} of {what}{place(part)}: only Word "
        "can settle these"
        for (part, what), count in others.items()
    ]

"""One reading of a Word paragraph for every edit and check: its characters, where each is
stored, and what stands between them.

Word keeps some visible characters as elements (a tab, a line break) and others inside a field
or a content control. A search that reads only `w:t` joins the words around them into text that
is not on the page, and an edit placed by such a search lands on other words.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from typing import Any

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_M = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"
_MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"

# Elements of a run that show as one character.
SYMBOLS = {
    W + "tab": "\t",
    W + "ptab": "\t",
    W + "br": "\n",
    W + "cr": "\n",
    W + "noBreakHyphen": "\u2011",
    W + "softHyphen": "\u00ad",
}
# They hold runs like the paragraph itself does. An edit can work inside them.
_PLAIN_HOLDERS = {W + name for name in ("hyperlink", "ins", "smartTag", "customXml", "dir", "bdo")}
# Their text is on the page, but Word or another person decides what it says.
_FIXED_HOLDERS = {
    W + "fldSimple": "the value of a field",
    W + "sdt": "a content control",
    W + "moveTo": "a tracked move",
}
# The text these show is typed by a person. Word works out what any other field shows, and writes
# it again.
_TYPED_FIELDS = {"HYPERLINK", "FORMTEXT"}
# No content of their own: a program's notes about pages and spelling.
_NOTES = {W + "lastRenderedPageBreak", W + "proofErr"}
# Something shown in the line that has no character here.
_SHOWN = {W + "sym", W + "ruby", W + "pgNum", _M + "oMath", _M + "oMathPara"}
_PICTURES = {W + "drawing", W + "pict", W + "object", _MC + "AlternateContent"} | {
    W + name for name in ("footnoteReference", "endnoteReference")
}
_FIELD_PARTS = {W + "fldChar", W + "instrText", W + "delInstrText"}


@dataclass(eq=False, slots=True)
class Character:
    text: str
    element: Any  # the `w:t`, or the element that shows as this character
    offset: int | None  # in the `w:t`; None for an element
    run: Any
    holder: Any  # the outermost element whose text is not for an edit to change
    revision: Any  # the pending insertion it belongs to
    field: Any  # the `w:fldChar` that begins the field whose result it is in
    computed: bool  # that result is Word's to write

    @property
    def fixed(self) -> str:
        """What it is a part of when a text edit is not to change it, or an empty string."""
        if self.holder is not None:
            return _FIXED_HOLDERS[self.holder.tag]
        return _FIXED_HOLDERS[W + "fldSimple"] if self.computed else ""


@dataclass(eq=False, slots=True)
class Object:
    """Anything but a character, with the number of characters before it."""

    at: int
    element: Any

    @property
    def shown(self) -> bool:
        return self.element.tag in _SHOWN

    @property
    def picture(self) -> bool:
        return self.element.tag in _PICTURES

    @property
    def field_part(self) -> bool:
        return self.element.tag in _FIELD_PARTS

    @property
    def mark(self) -> bool:
        """Nothing on the page: text can be edited across it."""
        return not (self.shown or self.picture or self.field_part)


@dataclass(eq=False, slots=True)
class ParagraphText:
    characters: list[Character] = field(default_factory=list)
    objects: list[Object] = field(default_factory=list)
    field_ends: dict[Any, Any] = field(default_factory=dict)

    @property
    def text(self) -> str:
        return "".join(c.text for c in self.characters)

    def between(self, start: int, end: int) -> Iterator[Object]:
        """What stands strictly inside characters `start` to `end`."""
        return (o for o in self.objects if start < o.at < end)


def fields_into(document: Any) -> dict[Any, list[tuple[Any, str]]]:
    """The paragraphs that a field from an earlier paragraph reaches, each with those fields, the
    outermost first: the `w:fldChar` that begins one, and its instruction. A field without an
    end is damage, not a reason to call the rest of the document its value."""
    into: dict[Any, list[tuple[Any, str]]] = {}
    open_fields: list[tuple[Any, list[str], list[Any]]] = []
    for element in document.iter(W + "p", W + "fldChar", W + "instrText"):
        kind = element.get(W + "fldCharType")
        if element.tag == W + "p":
            for _, _, reached in open_fields:
                reached.append(element)
        elif kind == "begin":
            open_fields.append((element, [], []))
        elif kind == "end" and open_fields:
            begin, instruction, reached = open_fields.pop()
            for paragraph in reached:
                into.setdefault(paragraph, []).insert(0, (begin, "".join(instruction)))
        elif element.tag == W + "instrText" and open_fields:
            open_fields[-1][1].append(element.text or "")
    return into


def read_paragraph(paragraph: Any, into: Sequence[tuple[Any, str]] = ()) -> ParagraphText:
    """The paragraph as a reader sees it with every tracked change accepted. A text box's
    paragraphs are not part of the one it is anchored in. `into` is what `fields_into` says of
    this paragraph; without it, the text of a field that began earlier counts as plain."""
    found = ParagraphText()
    # Fields nest. Each with whether its result has begun (what comes before that is not shown)
    # and its instruction.
    open_fields: list[list[Any]] = [[begin, True, said] for begin, said in into]

    def in_run(run: Any, holder: Any, revision: Any) -> None:
        for child in run:
            spots: list[tuple[str, int | None]] = []
            if any(not shown for _, shown, _ in open_fields):
                pass
            elif child.tag == W + "t":
                text = child.text or ""
                spots = [(ch, i) for i, ch in enumerate(text)]
            elif child.tag in SYMBOLS:
                spots = [(SYMBOLS[child.tag], None)]
            if not spots:
                if isinstance(child.tag, str) and child.tag not in _NOTES | {W + "rPr", W + "t"}:
                    found.objects.append(Object(len(found.characters), child))
                if child.tag == W + "fldChar":
                    kind = child.get(W + "fldCharType")
                    if kind == "begin":
                        open_fields.append([child, False, ""])
                    elif kind == "separate" and open_fields:
                        open_fields[-1][1] = True
                    elif kind == "end" and open_fields:
                        found.field_ends[open_fields.pop()[0]] = child
                elif child.tag == W + "instrText" and open_fields:
                    open_fields[-1][2] += child.text or ""
                continue
            within = open_fields[0][0] if open_fields else None
            kinds = {(instruction.split() or [""])[0].upper() for _, _, instruction in open_fields}
            computed = bool(kinds - _TYPED_FIELDS)
            for ch, offset in spots:
                found.characters.append(
                    Character(ch, child, offset, run, holder, revision, within, computed)
                )

    def visit(parent: Any, holder: Any, revision: Any) -> None:
        for child in parent:
            tag = child.tag
            if tag == W + "r":
                in_run(child, holder, revision)
            elif tag in _PLAIN_HOLDERS:
                visit(child, holder, child if tag == W + "ins" else revision)
            elif tag in _FIXED_HOLDERS:
                inner = child.find(W + "sdtContent") if tag == W + "sdt" else child
                outer = child if holder is None else holder
                visit(inner if inner is not None else (), outer, revision)
            elif isinstance(tag, str) and tag not in _NOTES | {W + "pPr"}:
                # Deleted text, bookmarks and comment marks too: an edit leaves them in place.
                found.objects.append(Object(len(found.characters), child))

    visit(paragraph, None, None)
    return found


def shown_text(element: Any) -> str:
    """The text of the paragraphs this table cell holds itself, one to a line."""
    own = [p for p in element.iter(W + "p") if next(p.iterancestors(element.tag)) is element]
    return "\n".join(read_paragraph(p).text for p in own)

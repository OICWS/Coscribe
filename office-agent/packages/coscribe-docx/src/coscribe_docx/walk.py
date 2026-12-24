"""The one walk through a Word story (the body, a header, a note): its paragraphs and tables in
order, also those in content controls, in table cells and in text boxes. Every reader that lists
or searches a document's text goes through it, so none misses what another shows."""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from copy import deepcopy
from dataclasses import dataclass
from itertools import pairwise
from typing import Any

from .text_map import ParagraphText, read_paragraph

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_M = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"
_MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
_KNOWN_TO_WORD = ("http://schemas.microsoft.com/office/", "http://schemas.openxmlformats.org/")
_HOLDERS = {W + name for name in ("customXml", "smartTag", "ins", "moveTo", "dir", "bdo")}
# Another file Word brings in when it opens this one.
_ELSEWHERE = {W + "altChunk": "an imported file", W + "subDoc": "a linked document"}
_DRAWN = "{http://schemas.openxmlformats.org/drawingml/2006/main}graphicData"
_DRAWINGS = {"chart": "a chart", "diagram": "a SmartArt drawing"}
# With these, every element the schema allows in a run is read, or named, or shows nothing.
_UNREAD = _ELSEWHERE | {
    "{urn:schemas-microsoft-com:vml}textpath": "WordArt",
    W + "object": "an embedded object",
    W + "contentPart": "a drawing by hand",
    W + "control": "a form control",
    W + "ddList": "a form field",
    W + "checkBox": "a form field",
    W + "pgNum": "a page number",
}
_UNREAD |= {
    W + part + size: "a date" for part in ("day", "month", "year") for size in ("Short", "Long")
}
# A picture has no text to read, and what a shape holds is read as a text box.
_READ_DRAWINGS = ("picture", "wordprocessingShape", "wordprocessingGroup", "wordprocessingCanvas")


@dataclass(slots=True)
class Paragraph:
    element: Any
    text: str
    boxes: list[list[Block]]
    """What stands in each text box anchored in it."""


@dataclass(slots=True)
class Cell:
    element: Any
    column: int
    """Its first column on the table's grid, from 1."""
    blocks: list[Block]

    @property
    def text(self) -> str:
        """Its own paragraphs, one to a line, without those of a table in it."""
        return "\n".join(b.text for b in self.blocks if isinstance(b, Paragraph))


@dataclass(slots=True)
class Table:
    element: Any
    rows: list[list[Cell]]
    """A merged cell once, where it begins."""


@dataclass(slots=True)
class Unread:
    element: Any
    what: str


Block = Paragraph | Table | Unread
Place = dict[str, int | str]


@dataclass(slots=True)
class Text:
    place: Place
    """`paragraph`, or `table`, `row` and `column`, of the story, and in `inside` the way on to
    a text box or an inner table."""
    text: str


def _held(parent: Any, tags: Iterable[str]) -> Iterator[Any]:
    """The children with these tags, through whatever Word wraps around them."""
    for child in parent if parent is not None else ():
        if child.tag in tags:
            yield child
        elif child.tag == W + "sdt":
            yield from _held(child.find(W + "sdtContent"), tags)
        elif child.tag in _HOLDERS:
            yield from _held(child, tags)
        elif child.tag == _MC + "AlternateContent":
            yield from _held(_shown_choice(child), tags)


def _shown_choice(alternate: Any) -> Any:
    """The branch Word shows: the first whose namespaces it knows, else the fallback."""
    for choice in alternate.iterfind(_MC + "Choice"):
        needs = [choice.nsmap.get(p, "") for p in choice.get("Requires", "").split()]
        if all(uri.startswith(_KNOWN_TO_WORD) for uri in needs):
            return choice
    return alternate.find(_MC + "Fallback")


def _boxes(elements: Iterable[Any]) -> Iterator[Any]:
    for child in elements:
        if child.tag == W + "txbxContent":
            yield child
        elif child.tag == _MC + "AlternateContent":
            if (shown := _shown_choice(child)) is not None:
                yield from _boxes(shown)
        else:
            yield from _boxes(child)


def _line(read: ParagraphText) -> str:
    # A break to the next page or column ends no line of text.
    pieces = [
        "" if c.element.get(W + "type") in ("page", "column") else c.text for c in read.characters
    ]
    for item in reversed(read.objects):
        if item.shown:
            pieces.insert(item.at, _shown_text(item.element))
        elif item.element.tag == _MC + "AlternateContent":
            pieces.insert(item.at, _alternate_line(item.element))
    return "".join(pieces)


def _shown_text(element: Any) -> str:
    if element.tag == W + "sym":
        # A place in a font, which no character stands for: Wingdings F0FE is a ticked box.
        return f"[{element.get(W + 'font', 'symbol')} {element.get(W + 'char', '')}]"
    said = element.iter(_M + "t", W + "t")
    return "".join(t.text or "" for t in said if t.getparent().getparent().tag != W + "rt")


def _alternate_line(alternate: Any) -> str:
    shown = _shown_choice(alternate)
    if shown is None:
        return ""
    if alternate.getparent().tag == W + "r":
        # Inside a run the branch holds what a run holds.
        run = deepcopy(shown)
        run.tag = W + "r"
        shown = [run]
    return _line(read_paragraph(shown))


def _paragraph(element: Any) -> Paragraph:
    read = read_paragraph(element)
    drawn = (item.element for item in read.objects if item.picture)
    return Paragraph(element, _line(read), [list(blocks(box)) for box in _boxes(drawn)])


def _number(properties: Any, name: str) -> int:
    node = properties.find(W + name) if properties is not None else None
    return int(node.get(W + "val", "0")) if node is not None else 0


def _cells(row: Any, first: bool) -> Iterator[Cell]:
    column = 1 + _number(row.find(W + "trPr"), "gridBefore")
    for cell in _held(row, {W + "tc"}):
        look = cell.find(W + "tcPr")
        merges = [m for name in ("vMerge", "hMerge") for m in cell.iterfind(f"{W}tcPr/{W}{name}")]
        goes_on = [m.tag for m in merges if m.get(W + "val", "continue") == "continue"]
        # Word shows nothing of the cells that a merged one covers.
        if not goes_on or (first and goes_on == [W + "vMerge"]):
            yield Cell(cell, column, list(blocks(cell)))
        column += max(1, _number(look, "gridSpan"))


def blocks(story: Any) -> Iterator[Block]:
    for element in _held(story, {W + "p", W + "tbl", *_ELSEWHERE}):
        if element.tag == W + "p":
            yield _paragraph(element)
        elif element.tag == W + "tbl":
            rows = _held(element, {W + "tr"})
            yield Table(element, [list(_cells(row, not at)) for at, row in enumerate(rows)])
        else:
            yield Unread(element, _ELSEWHERE[element.tag])


def _inner(at: Place, story: Iterable[Block], way: str = "") -> Iterator[Text]:
    for text in texts(story):
        steps = [f"{key} {value}" for key, value in text.place.items() if key != "inside"]
        if inside := text.place.get("inside"):
            steps.append(str(inside))
        yield Text({**at, "inside": ", ".join([way, *steps] if way else steps)}, text.text)


def _boxes_in(paragraph: Paragraph, at: Place) -> Iterator[Text]:
    for number, box in enumerate(paragraph.boxes, 1):
        yield from _inner(at, box, f"text box {number}")


def texts(story: Iterable[Block]) -> Iterator[Text]:
    """Each paragraph and each table cell with its place, empty ones too."""
    paragraph = table = 0
    for block in story:
        at: Place
        if isinstance(block, Paragraph):
            paragraph += 1
            at = {"paragraph": paragraph}
            yield Text(at, block.text)
            yield from _boxes_in(block, at)
        elif isinstance(block, Table):
            table += 1
            for number, row in enumerate(block.rows, 1):
                for cell in row:
                    at = {"table": table, "row": number, "column": cell.column}
                    yield Text(at, cell.text)
                    # Its own paragraphs are its text already.
                    yield from _inner(at, [b for b in cell.blocks if isinstance(b, Table)])
                    for own in cell.blocks:
                        if isinstance(own, Paragraph):
                            yield from _boxes_in(own, at)


def unread(story: Any) -> list[str]:
    """What the story shows that no reader here opens: another file, or something that
    keeps its words in its own way."""
    found = []
    for node in story.iter(*_UNREAD, _DRAWN):
        kind = (node.get("uri") or "").rpartition("/")[2]
        if kind not in _READ_DRAWINGS and _is_shown(node):
            found.append(_UNREAD.get(node.tag) or _DRAWINGS.get(kind, "a drawing"))
    return found


def _is_shown(node: Any) -> bool:
    """Whether it is in no deleted text and in no branch for another program."""
    if next(node.iterancestors(W + "del", W + "moveFrom"), None) is not None:
        return False
    above = [node, *node.iterancestors()]
    return all(
        _shown_choice(alternate) is branch
        for branch, alternate in pairwise(above)
        if alternate.tag == _MC + "AlternateContent"
    )


def stories(data: bytes) -> list[tuple[str, Any]]:
    """What a Word file of any kind (a document or template, with or without macros) shows, each
    story with its name, such as `footnote 2`. The body comes first and has none."""
    from .package import Package

    return list(Package(data).shown())


def all_texts(shown: Iterable[tuple[str, Any]]) -> Iterator[Text]:
    """`texts` of all `stories`, in one that is not the body with the way to it in `inside`."""
    for name, story in shown:
        yield from _inner({}, blocks(story), name) if name else texts(blocks(story))

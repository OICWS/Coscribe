"""The one walk through a Word story (the body, a header, a note): its paragraphs and tables in
order, also those in content controls, in table cells and in text boxes. Every reader that lists
or searches a document's text goes through it, so none misses what another shows."""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from copy import deepcopy
from dataclasses import dataclass
from typing import Any

from .text_map import ParagraphText, read_paragraph

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
M = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"
MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
_KNOWN_TO_WORD = ("http://schemas.microsoft.com/office/", "http://schemas.openxmlformats.org/")
HOLDERS = {W + name for name in ("customXml", "smartTag", "ins", "moveTo", "dir", "bdo")}
# Another file Word brings in when it opens this one.
ELSEWHERE = {W + "altChunk": "an imported file", W + "subDoc": "a linked document"}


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
        elif child.tag in HOLDERS:
            yield from _held(child, tags)
        elif child.tag == MC + "AlternateContent":
            yield from _held(shown_choice(child), tags)


def shown_choice(alternate: Any) -> Any:
    """The branch Word shows: the first whose namespaces it knows, else the fallback."""
    for choice in alternate.iterfind(MC + "Choice"):
        needs = [choice.nsmap.get(p, "") for p in choice.get("Requires", "").split()]
        if all(uri.startswith(_KNOWN_TO_WORD) for uri in needs):
            return choice
    return alternate.find(MC + "Fallback")


def _boxes(elements: Iterable[Any]) -> Iterator[Any]:
    for child in elements:
        if child.tag == W + "txbxContent":
            yield child
        elif child.tag == MC + "AlternateContent":
            if (shown := shown_choice(child)) is not None:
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
        elif item.element.tag == MC + "AlternateContent":
            pieces.insert(item.at, _alternate_line(item.element))
    return "".join(pieces)


def _shown_text(element: Any) -> str:
    if element.tag == W + "sym":
        # A place in a font, which no character stands for: Wingdings F0FE is a ticked box.
        return f"[{element.get(W + 'font', 'symbol')} {element.get(W + 'char', '')}]"
    said = element.iter(M + "t", W + "t")
    return "".join(t.text or "" for t in said if t.getparent().getparent().tag != W + "rt")


def _alternate_line(alternate: Any) -> str:
    shown = shown_choice(alternate)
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


def _cells(row: Any, first: bool) -> Iterator[tuple[Any, int]]:
    column = 1 + _number(row.find(W + "trPr"), "gridBefore")
    for cell in _held(row, {W + "tc"}):
        look = cell.find(W + "tcPr")
        merges = [m for name in ("vMerge", "hMerge") for m in cell.iterfind(f"{W}tcPr/{W}{name}")]
        goes_on = [m.tag for m in merges if m.get(W + "val", "continue") == "continue"]
        # Word shows nothing of the cells that a merged one covers.
        if not goes_on or (first and goes_on == [W + "vMerge"]):
            yield cell, column
        column += max(1, _number(look, "gridSpan"))


def _rows(table: Any) -> Iterator[Iterator[tuple[Any, int]]]:
    for i, row in enumerate(_held(table, {W + "tr"})):
        yield _cells(row, not i)


def blocks(story: Any) -> Iterator[Block]:
    for element in _held(story, {W + "p", W + "tbl", *ELSEWHERE}):
        if element.tag == W + "p":
            yield _paragraph(element)
        elif element.tag == W + "tbl":
            rows = [[Cell(c, col, list(blocks(c))) for c, col in row] for row in _rows(element)]
            yield Table(element, rows)
        else:
            yield Unread(element, ELSEWHERE[element.tag])


def paragraph_places(story: Any, path: str = "") -> Iterator[tuple[str, Any]]:
    """Addresses without materializing a whole table to return its first few cells."""
    paragraph = table = 0
    for child in _held(story, {W + "p", W + "tbl"}):
        if child.tag == W + "p":
            paragraph += 1
            place = f"{path}paragraph {paragraph}"
            yield place, child
            for number, box in enumerate(_boxes(child), 1):
                if next(box.iterancestors(W + "del", W + "moveFrom"), None) is None:
                    yield from paragraph_places(box, f"{place}, text box {number}, ")
        else:
            table += 1
            for row, cells in enumerate(_rows(child), 1):
                for cell, column in cells:
                    at = f"{path}table {table}, row {row}, column {column}, "
                    yield from paragraph_places(cell, at)


def paragraph_line(element: Any, limit: int) -> str | None:
    """Keep a very long text node out of the per-character map."""
    own = (t for t in element.iter(W + "t") if next(t.iterancestors(W + "p")) is element)
    if sum(len(t.text or "") for t in own) > limit:
        return None
    line = _line(read_paragraph(element))
    return line if len(line) <= limit else None


def inner_texts(at: Place, story: Iterable[Block], way: str = "") -> Iterator[Text]:
    for text in texts(story):
        steps = [f"{key} {value}" for key, value in text.place.items() if key != "inside"]
        if inside := text.place.get("inside"):
            steps.append(str(inside))
        yield Text({**at, "inside": ", ".join([way, *steps] if way else steps)}, text.text)


def _boxes_in(paragraph: Paragraph, at: Place) -> Iterator[Text]:
    for number, box in enumerate(paragraph.boxes, 1):
        yield from inner_texts(at, box, f"text box {number}")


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
                    yield from inner_texts(at, [b for b in cell.blocks if isinstance(b, Table)])
                    for own in cell.blocks:
                        if isinstance(own, Paragraph):
                            yield from _boxes_in(own, at)

"""What a slide says, read the same way for every reader: the text of its shapes, groups, tables,
charts, diagrams and notes. A part that can't be read is a passage of its own, so one bad chart
neither hides the rest of the deck nor passes for an empty one."""

from __future__ import annotations

import math
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal

from lxml import etree
from pptx.oxml.ns import qn

from .text_edit import paragraph_level
from .xmlns import A_NS, R_NS

_A = "{" + A_NS + "}"
_C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
_MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
_MATH = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"
DIAGRAM_NS = "http://schemas.openxmlformats.org/drawingml/2006/diagram"
_DGM = "{" + DIAGRAM_NS + "}"
_EMU_PER_PX = 9525
NOT_READ = "[unsupported chart data]"
NO_LABEL = "(no label)"
_BLANK = "-"

Kind = Literal[
    "title", "text", "row", "chart", "axes", "series", "picture", "notes", "unread"
]  # fmt: skip


@dataclass(frozen=True)
class Passage:
    """One thing a slide says. `shape` numbers the shape it is from, in drawing order; `cells`
    are a table row's; `chart` is a chart's kind; `level` is how deep a list's line is. An
    `unread` passage's text names the part."""

    kind: Kind
    text: str
    shape: int = 0
    cells: tuple[str, ...] = ()
    chart: str = ""
    level: int = 0


@dataclass(frozen=True)
class Series:
    """`points` are label and value as shown, or None where the file stores none to read."""

    name: str
    points: tuple[tuple[str, str], ...] | None
    pairs: bool = False

    def __str__(self) -> str:
        if self.points is None:
            return f"{self.name}: {NOT_READ}"
        shape = "({}, {})" if self.pairs else "{} {}"
        return f"{self.name}: " + ", ".join(shape.format(*point) for point in self.points)


@dataclass(frozen=True)
class ChartText:
    kind: str
    title: str
    axes: tuple[str, ...]
    series: tuple[Series, ...]


def walk(shapes: Any) -> Iterator[Any]:
    """Every shape in drawing order, a group's members in place of the group."""
    for shape in shapes:
        if hasattr(shape, "shapes"):
            yield from walk(shape.shapes)
        else:
            yield shape


def text_bodies(shape: Any) -> Iterator[Any]:
    """The text frames of one shape: its own, or one for each cell of its table."""
    if shape.has_text_frame:
        yield shape.text_frame
    if getattr(shape, "has_table", False):
        yield from (cell.text_frame for row in shape.table.rows for cell in row.cells)


def read_slide(slide: Any) -> Iterator[Passage]:
    title = slide.shapes.title
    title_element = title._element if title is not None else None
    for number, item in enumerate(_items(slide.shapes), 1):
        try:
            passages = list(
                _alternate(item, number)
                if isinstance(item, etree._Element)
                else _shape(item, number, item._element is title_element)
            )
        # Any one shape can be damaged in its own way: it is named, and the rest is still read.
        except Exception as exc:
            passages = [_unread(item, number, f"could not be read ({type(exc).__name__}: {exc})")]
        yield from passages
    yield from _notes(slide)


def read_chart(shape: Any) -> ChartText:
    chart = shape.chart
    try:
        kind = str(chart.chart_type).split(" ")[0].split(".")[-1].lower()
    # python-pptx names only some kinds of chart; the data of the others reads the same.
    except (AttributeError, IndexError, KeyError, NotImplementedError, ValueError):
        kind = ""
    root = chart._chartSpace
    plots = [
        n for n in root.iterfind(f"{_C}chart/{_C}plotArea/*") if n.find(_C + "ser") is not None
    ]
    series = tuple(s for plot in plots for s in _series(root, plot))
    axes = root.iterfind(f"{_C}chart/{_C}plotArea/*/{_C}title")
    return ChartText(
        kind,
        _chart_title(root, series),
        tuple(text for node in axes if (text := _words(node.find(_C + "tx")))),
        series,
    )


def diagram_text(shape: Any) -> list[str]:
    """The text of each node of a SmartArt diagram, from the diagram's own data part. Raises
    KeyError where the slide links to none."""
    graphic = shape._element.find(f"{_A}graphic/{_A}graphicData")
    ids = graphic.find(f"{_DGM}relIds") if graphic is not None else None
    if ids is None:
        raise KeyError("no diagram data")
    root = etree.fromstring(shape.part.related_part(ids.get(f"{{{R_NS}}}dm")).blob)
    nodes = (node.find(_DGM + "t") for node in root.iter(_DGM + "pt"))
    texts = (" ".join(_paragraphs(node, " ")) for node in nodes if node is not None)
    return [text.strip() for text in texts if text.strip()]


def _items(shapes: Any) -> Iterator[Any]:
    """`walk`, with the elements python-pptx passes over: those saved in two versions, for newer
    and older programs."""
    known = {shape._element: shape for shape in shapes}
    for element in shapes._element.iterchildren():
        if element.tag == _MC + "AlternateContent":
            yield element
        elif (shape := known.get(element)) is not None:
            if hasattr(shape, "shapes"):
                yield from _items(shape.shapes)
            else:
                yield shape


def _shape(shape: Any, number: int, is_title: bool) -> Iterator[Passage]:
    if shape.has_text_frame:
        if is_title:
            yield Passage("title", shape.text_frame.text, number)
            return
        for paragraph in shape.text_frame.paragraphs:
            if paragraph.text:
                yield Passage("text", paragraph.text, number, level=paragraph_level(paragraph._p))
    elif getattr(shape, "has_table", False):
        for row in shape.table.rows:
            cells = tuple(cell.text for cell in row.cells)
            yield Passage("row", " | ".join(cells), number, cells)
    elif getattr(shape, "has_chart", False):
        yield from _chart(shape, number)
    elif shape._element.tag == qn("p:graphicFrame"):
        if shape._element.find(f".//{_DGM}relIds") is None:
            yield _unread(shape, number, "is an embedded object, which is not read")
            return
        for text in diagram_text(shape):
            yield Passage("text", text, number)
    elif (image := _image(shape)) is not None:
        width, height = (round(v / _EMU_PER_PX) for v in (shape.width, shape.height))
        text = f"picture {shape.name!r}, {image.ext}, {width}x{height} px"
        yield Passage("picture", text, number)


def _chart(shape: Any, number: int) -> Iterator[Passage]:
    chart = read_chart(shape)
    yield Passage("chart", chart.title, number, chart=chart.kind)
    if chart.axes:
        yield Passage("axes", "; ".join(chart.axes), number)
    for series in chart.series:
        yield Passage("unread" if series.points is None else "series", str(series), number)
    if not chart.series:
        yield Passage("unread", NOT_READ, number)


def _alternate(element: Any, number: int) -> Iterator[Passage]:
    """The version for newer programs, which is what PowerPoint shows."""
    choice = element.find(_MC + "Choice")
    if choice is None:
        return
    for text in _paragraphs(choice):
        yield Passage("text", text, number)
    if any(True for _ in choice.iter(qn("p:graphicFrame"))):
        yield _unread(element, number, "is of a newer kind, which is not read")


def _notes(slide: Any) -> Iterator[Passage]:
    try:
        frame = slide.notes_slide.notes_text_frame if slide.has_notes_slide else None
        if frame is not None and frame.text.strip():
            yield Passage("notes", frame.text)
    except Exception as exc:
        yield Passage("unread", f"[the notes could not be read ({type(exc).__name__}: {exc})]")


def _unread(item: Any, number: int, why: str) -> Passage:
    element = item if isinstance(item, etree._Element) else item._element
    name = next((n.get("name") for n in element.iter(qn("p:cNvPr"))), "")
    uris = (node.get("uri", "") for node in element.iter(_A + "graphicData"))
    kind = "chart" if any("chart" in uri for uri in uris) else "object"
    return Passage("unread", f"[{kind} {name!r} {why}]", number)


def _image(shape: Any) -> Any:
    try:
        return shape.image
    # Not a picture, or one whose file is linked instead of stored in the deck.
    except (AttributeError, ValueError):
        return None


def _paragraphs(node: Any, line_break: str = "\v") -> list[str]:
    texts = (
        "".join(
            line_break if part.tag == _A + "br" else part.text or ""
            for part in paragraph.iter(_A + "t", _A + "br", _MATH + "t")
        )
        for paragraph in node.iter(_A + "p")
    )
    return [text for text in texts if text.strip()]


def _words(node: Any) -> str:
    """A chart's title, axis title or series name: typed into it, or taken from a cell."""
    if node is None:
        return ""
    if (typed := node.find(_C + "rich")) is not None:
        return "\n".join(_paragraphs(typed))
    cached = node.findall(f"{_C}strRef/{_C}strCache/{_C}pt/{_C}v")
    return " ".join(v.text for v in cached if v.text) or node.findtext(_C + "v") or ""


def _chart_title(root: Any, series: tuple[Series, ...]) -> str:
    title = root.find(f"{_C}chart/{_C}title")
    if title is None:
        return ""
    if title.find(_C + "tx") is not None:
        return _words(title.find(_C + "tx"))
    # A title left to PowerPoint shows the name of the only series.
    return series[0].name if len(series) == 1 else ""


def _series(root: Any, plot: Any) -> Iterator[Series]:
    found = sorted(plot.findall(_C + "ser"), key=_order)
    shared = next((cat for ser in found if (cat := ser.find(_C + "cat")) is not None), None)
    axes = {node.get("val") for node in plot.iterfind(_C + "axId")}
    formats = [
        axis.find(_C + "numFmt").get("formatCode", "")
        for axis in root.iterfind(f"{_C}chart/{_C}plotArea/*")
        if axis.tag in (_C + "catAx", _C + "dateAx")
        and axis.find(_C + "axId").get("val") in axes
        and axis.find(_C + "numFmt") is not None
    ]
    for number, ser in enumerate(found, 1):
        name = _words(ser.find(_C + "tx")) or f"Series {number}"
        if ser.find(_C + "xVal") is not None or ser.find(_C + "yVal") is not None:
            yield Series(name, _pairs(root, ser), pairs=True)
            continue
        own = ser.find(_C + "cat")
        labels = _labels(root, own if own is not None else shared, formats)
        values = _values(ser.find(_C + "val"))
        points = tuple(
            (labels.get(i) or NO_LABEL, values.get(i, _BLANK))
            for i in sorted(labels.keys() | values.keys())
        )
        yield Series(name, points if values else None)


def _pairs(root: Any, ser: Any) -> tuple[tuple[str, str], ...] | None:
    across = _labels(root, ser.find(_C + "xVal"), [])
    up, sizes = _values(ser.find(_C + "yVal")), _values(ser.find(_C + "bubbleSize"))
    if not across or _stored(ser.find(_C + "yVal"), "numCache", "numLit") is None:
        return None
    return tuple(
        (
            across.get(i) or _BLANK,
            up.get(i, _BLANK) + (f", size {sizes[i]}" if i in sizes else ""),
        )
        for i in sorted(across.keys() | up.keys())
    )


def _order(ser: Any) -> int:
    order = ser.find(_C + "order")
    return int(order.get("val", 0)) if order is not None else 0


def _points(cache: Any) -> dict[int, str]:
    return {
        int(point.get("idx", 0)): (point.findtext(_C + "v") or "").strip()
        for point in cache.iterfind(_C + "pt")
    }


def _stored(source: Any, *names: str) -> Any:
    """The cached or literal data of a series, by its element's name."""
    if source is None:
        return None
    return next((node for name in names for node in source.iter(_C + name)), None)


def _values(source: Any) -> dict[int, str]:
    cache = _stored(source, "numCache", "numLit")
    # A blank cell can leave out its whole point, so each point keeps its own index.
    found = _points(cache) if cache is not None else {}
    return {index: _number(value) or _BLANK for index, value in found.items()}


def _labels(root: Any, source: Any, axis_formats: list[str]) -> dict[int, str]:
    levels = _stored(source, "multiLvlStrCache")
    if levels is not None:
        return _joined([_points(level) for level in levels.iterfind(_C + "lvl")])
    cache = _stored(source, "strCache", "strLit")
    if cache is not None:
        return _points(cache)
    cache = _stored(source, "numCache", "numLit")
    if cache is None:
        return {}
    default = cache.findtext(_C + "formatCode") or ""
    own = {int(p.get("idx", 0)): p.get("formatCode") for p in cache.iterfind(_C + "pt")}
    return {
        i: _date(root, value, [own.get(i) or default, *axis_formats]) or _number(value)
        for i, value in _points(cache).items()
    }


def _joined(levels: list[dict[int, str]]) -> dict[int, str]:
    """The innermost level comes first, and an outer label stands until the next one."""
    if not levels:
        return {}
    labels = {}
    for index, label in levels[0].items():
        above = [
            level[max(starts)]
            for level in reversed(levels[1:])
            if (starts := [start for start in level if start <= index])
        ]
        labels[index] = " / ".join(part for part in (*above, label) if part)
    return labels


def _date(root: Any, value: str, formats: list[str]) -> str:
    """A date's serial number as the date, where the chart shows it as one."""
    from openpyxl.styles.numbers import is_date_format, is_timedelta_format
    from openpyxl.utils.datetime import CALENDAR_MAC_1904, CALENDAR_WINDOWS_1900, from_excel

    if not any(is_date_format(f) and not is_timedelta_format(f) for f in formats if f):
        return ""
    mac = root.find(_C + "date1904")
    since_1904 = mac is not None and mac.get("val", "1") in ("1", "true")
    try:
        day = from_excel(float(value), CALENDAR_MAC_1904 if since_1904 else CALENDAR_WINDOWS_1900)
    except (OverflowError, ValueError):
        return ""
    if isinstance(day, datetime) and day.time() == datetime.min.time():
        return day.date().isoformat()
    return day.isoformat(" ") if isinstance(day, datetime) else str(day)


def _number(value: str) -> str:
    """As written, without the float's empty decimals. An error such as #N/A stays itself."""
    try:
        number = float(value)
    except ValueError:
        return value
    if not math.isfinite(number):
        return value
    return str(int(number)) if number.is_integer() else str(number)

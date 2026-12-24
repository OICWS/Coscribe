"""A Doc's content written as a Word document (decision 0025): paragraphs, nested lists and
quotes, tables, native charts, callouts framed in their colour, and pictures at the size the editor
shows."""

from __future__ import annotations

import io
import re
from itertools import groupby
from typing import Any

from ..._docx_chart import add_chart_paragraph
from ..doc_body import (
    BodyBlock,
    Callout,
    ChartOf,
    DocBody,
    ListOf,
    Picture,
    Rule,
    Run,
    Runs,
    Table,
    Text,
    plain,
)
from ..markdown_blocks import Block
from ._style import CELL_MARGIN_TWIPS, EAST_ASIAN_FONT, LATIN_FONT, TITLE_STYLE
from ._xml import _code_look, _fill_docx_table, _section_at

# The Doc panel's chart colours (frontend lib/docChart.ts), so the Word file looks like the Doc.
_CHART_COLOURS = ("4F6EF7", "12A88A", "F59F00", "E0508A", "8A63E8", "6B7280")

# The colours the Doc editor draws a callout in (index.css), so a page and its Word file agree.
_COLOURS = {
    "NOTE": "4F6EF7",
    "TIP": "12A88A",
    "IMPORTANT": "8A63E8",
    "WARNING": "D98A00",
    "CAUTION": "D6443F",
}

# Children of w:pPr in schema order; the writer rejects a file whose children are out of it.
_PPR_ORDER = (
    "pStyle", "keepNext", "keepLines", "pageBreakBefore", "framePr", "widowControl", "numPr",
    "suppressLineNumbers", "pBdr", "shd", "tabs", "suppressAutoHyphens", "kinsoku", "wordWrap",
    "overflowPunct", "topLinePunct", "autoSpaceDE", "autoSpaceDN", "bidi", "adjustRightInd",
    "snapToGrid", "spacing", "ind", "contextualSpacing", "mirrorIndents", "suppressOverlap", "jc",
    "textDirection", "textAlignment", "textboxTightWrap", "outlineLvl", "divId", "cnfStyle", "rPr",
    "sectPr", "pPrChange",
)  # fmt: skip


def _put(ppr: Any, element: Any) -> None:
    """Add `element` to a paragraph's properties where the schema wants it, replacing its twin."""
    name = element.tag.rsplit("}", 1)[1]
    for old in ppr.findall(element.tag):
        ppr.remove(old)
    later = set(_PPR_ORDER[_PPR_ORDER.index(name) + 1 :])
    for child in ppr:
        if child.tag.rsplit("}", 1)[1] in later:
            child.addprevious(element)
            return
    ppr.append(element)


def _make(tag: str, **attributes: str) -> Any:
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    element = OxmlElement(tag)
    for key, value in attributes.items():
        element.set(qn(f"w:{key}"), value)
    return element


def _tint(colour: str) -> str:
    """The colour at 9% over white, as the editor's callout is."""
    channels = (int(colour[i : i + 2], 16) for i in (0, 2, 4))
    return "".join(f"{round(c * 0.09 + 255 * 0.91):02X}" for c in channels)


def _frame(paragraph: Any, colour: str, *, before: int, after: int, last: bool) -> None:
    ppr = paragraph._p.get_or_add_pPr()
    if not last:
        # A callout is not split from its label, nor one paragraph from the next, across a page.
        _put(ppr, _make("w:keepNext"))
    border = _make("w:pBdr")
    border.append(_make("w:left", val="single", sz="24", space="8", color=colour))
    # A rule inside the callout is itself a border.
    for rule in ppr.xpath("./w:pBdr/w:bottom"):
        border.append(rule)
    _put(ppr, border)
    _put(ppr, _make("w:shd", val="clear", color="auto", fill=_tint(colour)))
    _put(ppr, _make("w:spacing", before=str(before), after=str(after)))
    # The items of a list in the callout keep their own indents inside it.
    indent = paragraph.paragraph_format.left_indent
    left = 170 + (round(indent.twips) if indent else 0)
    ind = ppr.find(_make("w:ind").tag)
    hanging = {} if ind is None else {k: v for k, v in ind.attrib.items() if k.endswith("hanging")}
    framed = _make("w:ind", left=str(left))
    framed.attrib.update(hanging)
    _put(ppr, framed)


def _rule(paragraph: Any) -> None:
    """A horizontal rule: an empty line with a hairline under it."""
    ppr = paragraph._p.get_or_add_pPr()
    border = _make("w:pBdr")
    border.append(_make("w:bottom", val="single", sz="6", space="1", color="BFBFBF"))
    _put(ppr, border)
    _put(ppr, _make("w:spacing", before="60", after="120"))


def _place_picture(run: Any, picture: Picture, available: int) -> None:
    from docx.image.exceptions import UnrecognizedImageError
    from docx.shared import Inches
    from PIL import Image, ImageOps

    data, alt = picture.data, _writable(picture.alt)
    try:
        with Image.open(io.BytesIO(data)) as image:
            # Word readers can ignore camera orientation. Normalize only the export
            # copy before sizing it, leaving the uploaded bytes untouched.
            oriented = image.format in ("JPEG", "WEBP") and image.getexif().get(274) in range(2, 9)
            pixels = ImageOps.exif_transpose(image) if oriented else image
            if oriented and pixels.mode == "CMYK":
                pixels = pixels.convert("RGB")
                pixels.info.pop("icc_profile", None)  # a CMYK profile is not an RGB profile
            width, height = pixels.size
            if oriented or image.format == "WEBP":
                png = io.BytesIO()
                pixels.save(png, "PNG")
                data = png.getvalue()
        # The editor uses CSS pixels, independent of the image's print resolution.
        cx = min(available, Inches(width / 96))
        shape = run.add_picture(io.BytesIO(data), width=cx, height=round(cx * height / width))
        shape._inline.docPr.set("descr", alt)
    except (OSError, Image.DecompressionBombError, UnrecognizedImageError):
        run.add_text(f"[Picture: {alt}]" if alt else "[Picture]")


# What XML 1.0 cannot hold, and the separators of Unicode, which Word draws as boxes.
_UNWRITABLE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")
_SEPARATORS = re.compile("[\x85\u2028\u2029]")
# What `parse_inline_spans` would read as markup in a cell's plain words.
_MARKUP = re.compile(r"([\\*_`])")


def _writable(text: str) -> str:
    return _SEPARATORS.sub("\n", _UNWRITABLE.sub(" ", text))


def _numbering(document: Any, of: ListOf, level: int) -> int:
    """Define Word's nine native levels. Each source list gets its own counter."""
    from docx.oxml.ns import qn

    numbering = document.part.numbering_part.element
    ids = [int(n.get(qn("w:abstractNumId"))) for n in numbering.findall(qn("w:abstractNum"))]
    ident = max(ids, default=-1) + 1
    abstract = _make("w:abstractNum", abstractNumId=str(ident))
    abstract.append(_make("w:multiLevelType", val="multilevel"))
    for index in range(9):
        item = _make("w:lvl", ilvl=str(index))
        item.append(_make("w:start", val=str(of.start if index == level else 1)))
        item.append(_make("w:numFmt", val="decimal" if of.ordered else "bullet"))
        item.append(_make("w:lvlText", val=f"%{index + 1}." if of.ordered else "•"))
        abstract.append(item)
    numbering.insert_element_before(abstract, "w:num", "w:numIdMacAtCleanup")
    return int(numbering.add_num(ident).numId)


class DocWriter:
    def __init__(self, document: Any) -> None:
        self._document = document
        self._lists: dict[int, int] = {}
        section = document.sections[0]
        self._width = int(section.page_width - section.left_margin - section.right_margin)

    def write(self, body: DocBody) -> None:
        first = body.blocks[0] if body.blocks else None
        written = self._blocks(body.blocks)
        if isinstance(first, Text) and first.level == 1 and not first.depth:
            # The heading a document opens with is its title, set apart from its sections.
            written[0].style = self._document.styles[TITLE_STYLE]

    def _blocks(self, blocks: list[BodyBlock]) -> list[Any]:
        """Writes `blocks` in order and returns their paragraphs."""
        from docx.shared import Pt

        paragraphs: list[Any] = []
        previous: BodyBlock | None = None
        for block in blocks:
            if isinstance(block, Table):
                if isinstance(previous, Table):
                    # Word joins back-to-back tables into one.
                    paragraphs.append(self._document.add_paragraph())
                self._table(block)
            elif isinstance(block, Callout):
                paragraphs += self._callout(block)
            else:
                paragraph = self._one(block)
                if isinstance(previous, Table) and isinstance(block, Text) and not block.level:
                    # A table has no space of its own below it.
                    paragraph.paragraph_format.space_before = Pt(6)
                paragraphs.append(paragraph)
            previous = block
        return paragraphs

    def _one(self, block: Text | Rule | ChartOf) -> Any:
        if isinstance(block, Text):
            return self._text(block)
        if isinstance(block, Rule):
            paragraph = self._document.add_paragraph()
            _rule(paragraph)
            return paragraph
        from docx.shared import Inches

        normal = self._document.styles["Normal"].font.name or LATIN_FONT
        return add_chart_paragraph(
            self._document,
            block.kind,
            [_writable(name) for name in block.categories],
            {_writable(name): values for name, values in block.series.items()},
            _writable(block.title),
            self._width,
            int(Inches(3.2)),
            (normal, EAST_ASIAN_FONT),
            _CHART_COLOURS,
        )

    def _text(self, text: Text) -> Any:
        document = self._document
        paragraph = (
            document.add_heading("", level=text.level) if text.level else document.add_paragraph()
        )
        ppr = paragraph._p.get_or_add_pPr()
        if text.depth:
            indent = {"left": str(360 * text.depth)}
            if text.item:
                indent["hanging"] = "360"
                self._number(paragraph, text, text.item)
            elif text.quote and not text.level:
                paragraph.style = "Quote"
            _put(ppr, _make("w:ind", **indent))
        elif not text.level and plain(text.runs).rstrip().endswith((":", "：")):
            # It introduces what follows (a list, a table, a chart), so it stays with it.
            ppr.get_or_add_keepNext()
        self._runs(paragraph, text.runs, self._width - 635 * 360 * text.depth)
        return paragraph

    def _number(self, paragraph: Any, text: Text, of: ListOf) -> None:
        level = min(8, text.depth - 1)
        if not text.level:
            paragraph.style = "List Number" if of.ordered else "List Bullet"
        number = 0  # A task item stands without a bullet, its box in front.
        if not text.task:
            if of.ident not in self._lists:
                self._lists[of.ident] = _numbering(self._document, of, level)
            number = self._lists[of.ident]
        num = paragraph._p.get_or_add_pPr().get_or_add_numPr()
        num.get_or_add_ilvl().val = 0 if text.task else level
        num.get_or_add_numId().val = number

    def _table(self, table: Table) -> None:
        from docx.shared import Twips

        rows = [[_MARKUP.sub(r"\\\1", _writable(plain(c))) for c in row] for row in table.rows]

        def fill(paragraph: Any, row: int, column: int, width: int) -> None:
            if column < len(table.rows[row]):
                room = max(1, width - Twips(2 * CELL_MARGIN_TWIPS))
                self._runs(paragraph, table.rows[row][column], room)

        _fill_docx_table(
            self._document,
            Block(kind="table", rows=rows, header=table.header),
            _section_at(self._document),
            fill=fill,
        )

    def _callout(self, callout: Callout) -> list[Any]:
        from docx.shared import Pt, RGBColor

        colour = _COLOURS[callout.kind]
        head = self._document.add_paragraph()
        label = head.add_run(callout.kind)
        label.bold = True
        label.font.size = Pt(8.5)
        label.font.color.rgb = RGBColor.from_string(colour)
        inside = self._blocks(callout.body)
        _frame(head, colour, before=120, after=20, last=not inside)
        for index, paragraph in enumerate(inside, start=1):
            last = index == len(inside)
            _frame(paragraph, colour, before=0, after=120 if last else 60, last=last)
        return [head, *inside]

    def _runs(self, paragraph: Any, runs: Runs, width: int) -> None:
        for link, linked in groupby(runs, key=lambda run: run.link):
            made = [self._run(paragraph, run, width) for run in linked]
            if link:
                _link(paragraph, made, link)

    def _run(self, paragraph: Any, run: Run, width: int) -> Any:
        made = paragraph.add_run(_writable(run.text))
        if run.picture:
            _place_picture(made, run.picture, max(1, width))
        for look in ("bold", "italic"):
            if getattr(run, look):
                setattr(made, look, True)
        if run.strike:
            made.font.strike = True
        if run.code:
            _code_look(made)
        return made


def _link(paragraph: Any, runs: list[Any], url: str) -> None:
    from docx.opc.constants import RELATIONSHIP_TYPE
    from docx.oxml.ns import qn
    from docx.shared import RGBColor

    link = _make("w:hyperlink")
    target = paragraph.part.relate_to(url, RELATIONSHIP_TYPE.HYPERLINK, is_external=True)
    link.set(qn("r:id"), target)
    runs[0]._r.addprevious(link)
    for run in runs:
        run.font.color.rgb = RGBColor.from_string("0563C1")
        run.underline = True
        link.append(run._r)

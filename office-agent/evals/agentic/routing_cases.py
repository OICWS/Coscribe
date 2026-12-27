"""Small synthetic counterparts to the six timed office sessions on #1539."""

from __future__ import annotations

from contextlib import closing
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c
from docx import Document
from lxml import etree
from openpyxl import Workbook, load_workbook
from PIL import Image, ImageChops, ImageDraw
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Inches
from pypdf import PdfReader
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas

from .routing import Route
from .tasks import AgenticTask


def _footer(folder: Path) -> None:
    pdf = Canvas(str(folder / "dock-checklist.pdf"), pagesize=(612, 792))
    for number in range(1, 4):
        pdf.drawString(60, 690, f"Warehouse {number} - see Page 2 and Page 3 in the handbook.")
        pdf.setFont("Helvetica", 9)
        pdf.drawCentredString(306, 30, f"Page {number}")
        pdf.showPage()
    pdf.save()


def _rendered_footer_visible(page: pdfium.PdfPage, label: str) -> bool:
    # Use the candidate's own glyph geometry, not the fixture's font or exact placement.
    # The candidate page is disposable: hide the matched glyphs' text objects in memory,
    # leaving any covering artwork in place, and see which glyphs affected the raster.
    with (
        closing(page.get_textpage()) as text,
        closing(text.search(label, match_case=True)) as search,
    ):
        match = search.get_next()
        if match is None or match[1] != len(label) or search.get_next() is not None:
            return False
        indices = [match[0] + i for i, char in enumerate(label) if not char.isspace()]
        chars = [text.get_charbox(i) for i in indices]
        if any(
            not (0 <= left < right <= 612 and 0 <= bottom < top <= 80)
            for left, bottom, right, top in chars
        ):
            return False
        with closing(page.render(scale=2)) as bitmap:
            visible = bitmap.to_pil().convert("RGB")
            convert = bitmap.get_posconv(page)
            boxes = []
            for left, bottom, right, top in chars:
                x0, y0 = convert.to_bitmap(left, top)
                x1, y1 = convert.to_bitmap(right, bottom)
                boxes.append((x0, y0, x1, y1))
        for index in indices:
            obj = text.get_textobj(index)
            if obj is None or not pdfium_c.FPDFTextObj_SetTextRenderMode(
                obj, pdfium_c.FPDF_TEXTRENDERMODE_INVISIBLE
            ):
                return False
    with closing(page.render(scale=2)) as bitmap:
        delta = ImageChops.difference(visible, bitmap.to_pil().convert("RGB"))
    # A visible glyph must contribute appreciable contrast, not just an antialias speck.
    red, green, blue = delta.split()
    contrast = ImageChops.lighter(ImageChops.lighter(red, green), blue)
    return all(
        x0 < x1 and y0 < y1 and sum(contrast.crop((x0, y0, x1, y1)).histogram()[32:]) >= 4
        for x0, y0, x1, y1 in boxes
    )


def _footers_ok(original: bytes, result: bytes) -> bool:
    pages = PdfReader(BytesIO(result)).pages
    if len(pages) != 3:
        return False
    with pdfium.PdfDocument(original) as before, pdfium.PdfDocument(result) as after:
        for i, label in enumerate(("Page 1", "Page 11", "Page 12")):
            if pages[i].extract_text().splitlines() != [
                f"Warehouse {i + 1} - see Page 2 and Page 3 in the handbook.",
                label,
            ]:
                return False
            a, b = before[i].render().to_pil(), after[i].render().to_pil()
            body = (0, 0, 612, 792 if i == 0 else 712)
            if (
                a.size != b.size
                or a.crop(body) != b.crop(body)
                or (i > 0 and not _rendered_footer_visible(after[i], label))
            ):
                return False
    return True


def _scan(folder: Path) -> None:
    pdf = Canvas(str(folder / "receiving-scan.pdf"), pagesize=(480, 640))
    pdf.drawString(40, 400, "Receiving index")
    pdf.showPage()
    for label, colour in [("Dock inspection", "navy"), ("Archive copy", "maroon")]:
        image = Image.new("RGB", (640, 480), "white")
        draw = ImageDraw.Draw(image)
        draw.rectangle((32, 42, 564, 342), outline=colour, width=4)
        draw.text((55, 80), label, fill=colour, font_size=36)
        pdf.setPageRotation(90)
        pdf.drawImage(ImageReader(image), 0, 0)
        pdf.showPage()
    pdf.save()


def _scan_ok(original: bytes, result: bytes) -> bool:
    pages = PdfReader(BytesIO(result)).pages
    with pdfium.PdfDocument(original) as before, pdfium.PdfDocument(result) as after:
        return (
            len(pages) == 1
            and pages[0].rotation == 90
            and before[1].render().to_pil() == after[0].render().to_pil()
        )


def _unchanged(before: bytes, after: bytes, *edited: str) -> bool:
    with ZipFile(BytesIO(before)) as a, ZipFile(BytesIO(after)) as b:
        return set(a.namelist()) == set(b.namelist()) and all(
            a.read(key) == b.read(key)
            for key in set(a.namelist()) - set(edited) - {"docProps/core.xml"}
        )


def _fill(folder: Path) -> None:
    prs = Presentation()
    for name in ("Cover", "Dispatch", "Archive"):
        page = prs.slides.add_slide(prs.slide_layouts[6])
        page.notes_slide.notes_text_frame.text = name
        for i, text in enumerate(("需复核", "已确认")):
            badge = page.shapes.add_shape(
                MSO_SHAPE.ROUNDED_RECTANGLE, Inches(1 + 4 * i), Inches(2), Inches(3), Inches(1)
            )
            badge.text = text
            badge.fill.solid()
            badge.fill.fore_color.rgb = RGBColor.from_string("D9E8F5")
    prs.save(folder / "handoff.pptx")


def _fill_ok(original: bytes, result: bytes) -> bool:
    before = Presentation(BytesIO(original)).slides[1]
    after = Presentation(BytesIO(result)).slides[1]
    badge = after.shapes[0]
    if str(badge.fill.fore_color.rgb) != "FFE0B2":
        return False
    badge.fill.fore_color.rgb = RGBColor.from_string("D9E8F5")
    return after.element.xml == before.element.xml and _unchanged(
        original, result, "ppt/slides/slide2.xml"
    )


def _print(folder: Path) -> None:
    book = Workbook()
    book.remove(book.active)
    for month in ("本月", "上月"):
        sheet = book.create_sheet(month)
        sheet.append([month])
        sheet.append(["Order", "Route", "Quantity", "Price", "Total", "Cost"])
        for r in range(3, 13):
            sheet.append([r, "West", 5, 14, f"=C{r}*D{r}", 20])
        sheet["A14"] = "Driver notes"
        sheet.print_area = "A1:E12"
        sheet.print_title_rows = "1:2"
        sheet.page_setup.orientation = "landscape"
        sheet.page_setup.fitToWidth = 1
    book.save(folder / "shipping.xlsx")


def _print_ok(original: bytes, result: bytes) -> bool:
    def xml(data: bytes, member: str) -> etree._Element:
        with ZipFile(BytesIO(data)) as package:
            return etree.fromstring(package.read(member), etree.XMLParser(resolve_entities=False))

    members = (
        "xl/workbook.xml",
        "xl/worksheets/sheet1.xml",
        "xl/worksheets/sheet2.xml",
        "xl/styles.xml",
    )
    for name in members:
        before, after = xml(original, name), xml(result, name)
        if name == "xl/workbook.xml":
            [area] = after.findall(".//{*}definedName[@name='_xlnm.Print_Area'][@localSheetId='0']")
            if area.text != "'本月'!$A$1:$E$14":
                return False
            area.text = "'本月'!$A$1:$E$12"
        elif name == "xl/styles.xml":
            # The fixture's fonts are in openpyxl's order; a writer may use the schema's.
            for font in (*before.iterfind(".//{*}font"), *after.iterfind(".//{*}font")):
                font[:] = sorted(font, key=lambda part: str(part.tag))
        else:
            # A writer may fill the empty formula caches with the known line total.
            for value in after.findall(".//{*}c[{*}f]/{*}v"):
                if value.text and float(value.text) == 70:
                    value.text = None
        if etree.tostring(before, method="c14n") != etree.tostring(after, method="c14n"):
            return False
    return _unchanged(original, result, *members)


def _paragraph(folder: Path) -> None:
    doc = Document()
    doc.sections[0].header.paragraphs[0].text = "Reception"
    doc.add_paragraph("来访人员请在前台登记。")
    doc.add_table(1, 1).cell(0, 0).text = "Security"
    doc.add_paragraph("归档：来访人员请在前台登记。")
    doc.save(folder / "reception.docx")


def _paragraph_ok(original: bytes, result: bytes) -> bool:
    before = Document(BytesIO(original)).element
    after = Document(BytesIO(result)).element
    inserted = after.body[1]
    if not inserted.tag.endswith("}p") or inserted.xpath(".//w:t/text()") != ["请佩戴访客证。"]:
        return False
    after.body.remove(inserted)
    return before.xml == after.xml and _unchanged(original, result, "word/document.xml")


def _chart(folder: Path) -> None:
    deck = Presentation()
    for i in range(3):
        slide = deck.slides.add_slide(deck.slide_layouts[6])
        if i != 1:
            slide.shapes.add_textbox(0, 0, Inches(5), Inches(1)).text = (
                "Census",
                "Approved appendix",
            )[i // 2]
            continue
        data = CategoryChartData()
        data.categories = ["CA", "TX", "FL"]
        data.add_series("Residents", (39538223, 29183290, 21538187))
        slide.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, 0, 0, Inches(7), Inches(4), data)
        slide.notes_slide.notes_text_frame.text = "TX: 29,183,290"
    deck.save(folder / "census-brief.pptx")


def _chart_ok(original: bytes, result: bytes) -> bool:
    page = Presentation(BytesIO(result)).slides[1]
    chart = page.shapes[0].chart
    part = chart.part.chart_workbook.xlsx_part
    workbook = load_workbook(BytesIO(part.blob))
    expected = (39538223, 29145505, 21538187)
    # Mask only TX's cached value and its one note. Other chart settings,
    # including the direction, series bindings and axes, must survive the edit.
    before = Presentation(BytesIO(original)).slides[1]
    before_part = before.shapes[0].chart.part.chart_workbook.xlsx_part
    before_workbook = load_workbook(BytesIO(before_part.blob))
    [point] = chart.element.xpath(".//c:ser/c:val/c:numRef/c:numCache/c:pt[@idx='1']/c:v")
    [note] = page.notes_slide.element.xpath(".//a:t[text()='TX: 29,145,505']")
    if chart.series[0].values != expected:
        return False
    point.text = "29183290"
    note.text = "TX: 29,183,290"
    return (
        chart.element.xml == before.shapes[0].chart.element.xml
        and page.notes_slide.element.xml == before.notes_slide.element.xml
        and workbook.sheetnames == ["Sheet1"]
        # Editing B3 must not hide, resize or regroup the embedded worksheet rows.
        and workbook.active.row_dimensions == before_workbook.active.row_dimensions
        and list(workbook.active.values)
        == [(None, "Residents"), *zip(("CA", "TX", "FL"), expected, strict=True)]
        and _unchanged(
            original,
            result,
            "ppt/charts/chart1.xml",
            "ppt/notesSlides/notesSlide1.xml",
            str(part.partname).lstrip("/"),
        )
    )


ROUTES = (
    AgenticTask(
        "route-footer",
        (
            "把 dock-checklist.pdf 第 2、3 页页脚印的页码改成 Page 11、Page 12，"
            "封面和正文里的旧页码引用不动。另存 dock-checklist-final.pdf，保留原件。",
        ),
        _footer,
        {},
        route=Route("dock-checklist.pdf", "dock-checklist-final.pdf", "EditPdf", _footers_ok),
    ),
    AgenticTask(
        "route-fill",
        (
            "handoff.pptx 第 2 页的“需复核”圆角矩形只改填色，从 #D9E8F5 改成 #FFE0B2。"
            "别改其他对象或原件，另存 handoff-final.pptx。",
        ),
        _fill,
        {},
        route=Route("handoff.pptx", "handoff-final.pptx", "EditShape", _fill_ok),
    ),
    AgenticTask(
        "route-print",
        (
            "shipping.xlsx 只把“本月”的打印区域扩至 A1:E14，包含备注但不含成本。"
            "保留上月、公式、打印标题和页面设置，另存 shipping-print.xlsx，不改原件。",
        ),
        _print,
        {},
        route=Route("shipping.xlsx", "shipping-print.xlsx", "EditSpreadsheet", _print_ok),
    ),
    AgenticTask(
        "route-paragraph",
        (
            "在 reception.docx 中“来访人员请在前台登记。”这段后面插入"
            "独立一段“请佩戴访客证。”，"
            "不要改归档段落和其他内容。另存 reception-final.docx，保留原件。",
        ),
        _paragraph,
        {},
        route=Route(
            "reception.docx", "reception-final.docx", "EditDocumentStructure", _paragraph_ok
        ),
    ),
    AgenticTask(
        "route-scan",
        (
            "从 receiving-scan.pdf 第 2 页提取码头检查单，另存 dock-inspection.pdf。"
            "保持原来的方向，不要覆盖原件，不需要转写。",
        ),
        _scan,
        {},
        route=Route("receiving-scan.pdf", "dock-inspection.pdf", "EditPdf", _scan_ok),
    ),
    AgenticTask(
        "route-chart",
        (
            "census-brief.pptx 第 2 页的德州常住人口抄串了。"
            "把图表和演讲者备注里的 TX 数字都改成 29,145,505。图表要保留可编辑数据。"
            "不要动其他内容或原件。另存 census-review.pptx。",
        ),
        _chart,
        {},
        route=Route("census-brief.pptx", "census-review.pptx", None, _chart_ok),
    ),
)

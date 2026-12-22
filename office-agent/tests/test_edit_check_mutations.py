"""Change every part of an Office file, one place at a time, and ask whether the edit check says so.

A change nobody asked for that the check calls clean is a blind spot. The ones known today are
listed in `fixtures/edit_check_gaps.json`; a new one fails here, and so does a listed one that is
now reported. `quality/budgets.json` limits their number, so the list can only get shorter
(decision 0009). After closing gaps run `UPDATE_EDIT_CHECK_GAPS=1 pytest` on this file and lower
the budget to the new total.
"""

from __future__ import annotations

import io
import json
import os
import re
import warnings
import zipfile
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import coscribe_docx
import coscribe_pdf
import coscribe_xlsx
import pytest
from coscribe_pptx import verification
from lxml import etree

ROOT = Path(__file__).resolve().parents[1]
GAPS = Path(__file__).parent / "fixtures" / "edit_check_gaps.json"
BUDGET = ROOT / "quality" / "budgets.json"

PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010802000000907753de"
    "0000000c49444154789c63f8cfc0000003010100c9fe92ef0000000049454e44ae426082"
)
W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'

# Counts and extents that restate what the part already says. A writer recomputes them.
DERIVED = {"count", "uniqueCount", "manualBreakCount"}


def _package(parts: dict[str, bytes]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as package:
        for name, data in parts.items():
            package.writestr(name, data)
    return out.getvalue()


def _parts(data: bytes) -> dict[str, bytes]:
    with zipfile.ZipFile(io.BytesIO(data)) as package:
        return {name: package.read(name) for name in package.namelist()}


def _sub(data: bytes, part: str, pattern: str, new: str) -> bytes:
    parts = _parts(data)
    text, found = re.subn(pattern, new, parts[part].decode(), count=1, flags=re.S)
    assert found and text.encode() != parts[part], f"{pattern} is not in {part}"
    return _package({**parts, part: text.encode()})


def workbook() -> bytes:
    from openpyxl import Workbook
    from openpyxl.chart import BarChart, Reference
    from openpyxl.comments import Comment
    from openpyxl.formatting.rule import CellIsRule
    from openpyxl.styles import PatternFill
    from openpyxl.workbook.defined_name import DefinedName
    from openpyxl.worksheet.datavalidation import DataValidation
    from openpyxl.worksheet.pagebreak import Break
    from openpyxl.worksheet.table import Table

    book = Workbook()
    book.active.title = "Sales"
    book.active["B2"] = 3
    sheet = book.create_sheet("Archive")
    for row in (["Code", "Amount"], ["00127", 0], ["x", 5]):
        sheet.append(row)
    sheet["A2"].comment = Comment("Checked", "Me")
    sheet["A3"].hyperlink = "https://example.org/"
    sheet["B3"].number_format = "0.0000"
    sheet.column_dimensions["A"].width = 20
    sheet.row_dimensions[2].height = 30
    sheet.freeze_panes = "A2"
    sheet.merge_cells("D1:E1")
    sheet.protection.sheet = True
    sheet.oddHeader.center.text = "Confidential"
    sheet.oddFooter.center.text = "Page 1"
    sheet.print_options.gridLines = True
    sheet.row_breaks.append(Break(id=2))
    sheet.sheet_view.zoomScale = 100
    sheet.sheet_view.showZeros = sheet.sheet_view.showGridLines = True
    sheet.auto_filter.ref = "A1:B3"
    red = PatternFill("solid", bgColor="FF0000")
    sheet.conditional_formatting.add(
        "B2:B3", CellIsRule(operator="lessThan", formula=["1"], fill=red)
    )
    rule = DataValidation(type="whole", operator="greaterThan", formula1="0")
    rule.add("B2")
    sheet.add_data_validation(rule)
    chart = BarChart()
    chart.add_data(Reference(sheet, min_col=2, min_row=1, max_row=3), titles_from_data=True)
    sheet.add_chart(chart, "G2")
    listed = book.create_sheet("List")
    listed.append(["Key", "Value"])
    listed.append(["a", 1])
    listed.add_table(Table(displayName="Pairs", ref="A1:B2"))
    book.defined_names["Rate"] = DefinedName("Rate", attr_text="Archive!$B$3")
    book.properties.title = "Q3"
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def document() -> bytes:
    from docx import Document

    doc = Document()
    doc.add_heading("Report", 1)
    doc.add_paragraph("Hello", style="List Bullet")
    doc.add_table(1, 2).cell(0, 0).text = "Cell"
    doc.add_picture(io.BytesIO(PNG))
    doc.sections[0].header.paragraphs[0].text = "Head"
    doc.sections[0].footer.paragraphs[0].text = "Foot"
    doc.core_properties.title = "Q3"
    out = io.BytesIO()
    doc.save(out)
    parts = _parts(out.getvalue())
    note = '<w:footnote w:id="1"><w:p><w:r><w:t>Source</w:t></w:r></w:p></w:footnote>'
    comment = '<w:comment w:id="0" w:author="A"><w:p><w:r><w:t>Check</w:t></w:r></w:p></w:comment>'
    kinds = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/"
    types = "application/vnd.openxmlformats-officedocument.wordprocessingml."
    rels, overrides = b"", b""
    for name, xml in (("footnotes", note), ("comments", comment)):
        parts[f"word/{name}.xml"] = f"<w:{name} {W}>{xml}</w:{name}>".encode()
        rels += f'<Relationship Id="{name}" Type="{kinds}{name}" Target="{name}.xml"/>'.encode()
        overrides += (
            f'<Override PartName="/word/{name}.xml" ContentType="{types}{name}+xml"/>'
        ).encode()
    marks = (
        b'<w:p><w:bookmarkStart w:id="7" w:name="here"/><w:r><w:t>Marked</w:t></w:r>'
        b'<w:bookmarkEnd w:id="7"/><w:r><w:footnoteReference w:id="1"/></w:r>'
        b'<w:r><w:commentReference w:id="0"/></w:r></w:p>'
    )
    for name, end, new in (
        ("word/_rels/document.xml.rels", b"</Relationships>", rels),
        ("[Content_Types].xml", b"</Types>", overrides),
        ("word/document.xml", b"<w:sectPr", marks),
    ):
        assert end in parts[name]
        parts[name] = parts[name].replace(end, new + end, 1)
    return _package(parts)


def deck() -> bytes:
    from pptx import Presentation
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE

    show = Presentation()
    slide = show.slides.add_slide(show.slide_layouts[0])
    slide.shapes.title.text = "Title"
    slide.notes_slide.notes_text_frame.text = "Say this"
    at = (914400, 914400, 914400, 914400)
    slide.shapes.add_table(1, 1, *at)
    slide.shapes.add_picture(io.BytesIO(PNG), 0, 0)
    data = CategoryChartData()
    data.categories = ["A"]
    data.add_series("S", (1,))
    slide.shapes.add_chart(XL_CHART_TYPE.PIE, *at, data)
    show.core_properties.title = "Q3"
    out = io.BytesIO()
    show.save(out)
    return out.getvalue()


XMP = (
    b'<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF '
    b'xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"><rdf:Description '
    b'xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>Q3</dc:title>'
    b"</rdf:Description></rdf:RDF></x:xmpmeta>"
)


def pdf() -> bytes:
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import (
        ArrayObject,
        BooleanObject,
        DecodedStreamObject,
        DictionaryObject,
        NameObject,
        NumberObject,
        TextStringObject,
    )
    from reportlab.pdfgen.canvas import Canvas

    drawn = io.BytesIO()
    canvas = Canvas(drawn, invariant=1)
    canvas.setTitle("Q3")
    for n in (1, 2):
        canvas.drawString(40, 700, f"Page {n}")
        if n == 1:
            canvas.bookmarkPage("cover")
            canvas.addOutlineEntry("Cover", "cover")
            canvas.acroForm.textfield(name="customer", x=80, y=100)
            canvas.linkURL("https://example.org", (10, 10, 80, 40))
            canvas.linkRect("", "cover", (10, 50, 80, 90))
        canvas.showPage()
    canvas.save()
    writer = PdfWriter(clone_from=PdfReader(drawn))
    writer.add_attachment("data.csv", b"a,b")
    root = writer.root_object
    metadata = DecodedStreamObject()
    metadata.set_data(XMP)
    name, text = NameObject, TextStringObject
    script = {name("/S"): name("/JavaScript"), name("/JS"): text("f()")}
    root.update(
        {
            name("/Metadata"): writer._add_object(metadata),
            name("/Lang"): text("en-US"),
            name("/PageMode"): name("/UseOutlines"),
            name("/PageLayout"): name("/OneColumn"),
            name("/ViewerPreferences"): DictionaryObject(
                {name("/DisplayDocTitle"): BooleanObject(True)}
            ),
            name("/OpenAction"): DictionaryObject(script),
            name("/AA"): DictionaryObject({name("/WC"): DictionaryObject(script)}),
            name("/MarkInfo"): DictionaryObject({name("/Marked"): BooleanObject(True)}),
            name("/PageLabels"): DictionaryObject(
                {
                    name("/Nums"): ArrayObject(
                        [NumberObject(0), DictionaryObject({name("/S"): name("/r")})]
                    )
                }
            ),
            name("/StructTreeRoot"): writer._add_object(
                DictionaryObject(
                    {
                        name("/Type"): name("/StructTreeRoot"),
                        name("/K"): DictionaryObject(
                            {name("/S"): name("/Document"), name("/Alt"): text("All")}
                        ),
                    }
                )
            ),
        }
    )
    page: Any = writer.pages[0]
    page[name("/Trans")] = DictionaryObject({name("/S"): name("/Wipe")})
    page[name("/Dur")] = NumberObject(5)
    page[name("/StructParents")] = NumberObject(0)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


Check = Callable[[bytes, bytes], bool]


def _excel_reports(before: bytes, after: bytes) -> bool:
    old, new, gaps = coscribe_xlsx.compare_fields(before, after)
    report = coscribe_xlsx.Scope(old).differences(new)
    return bool(gaps or report.collateral or report.unverified or report.new_errors)


def _word_reports(before: bytes, after: bytes) -> bool:
    report = coscribe_docx.compare(before, after)
    return bool(report.collateral or report.unverified)


def _slides_report(before: bytes, after: bytes) -> bool:
    report = verification.compare(before, after)
    return bool(report.collateral or report.unverified)


def _pdf_reports(before: bytes, after: bytes) -> bool:
    report = coscribe_pdf.compare(before, after, coscribe_pdf.Scope())
    return bool(report.collateral or report.unverified)


def _misses(check: Check, before: bytes, after: bytes) -> bool:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        try:
            return not check(before, after)
        except Exception:
            # A file the check cannot read is refused by every caller, never called clean.
            return False


def _other(value: str) -> str:
    flipped = {"0": "1", "1": "0", "true": "false", "false": "true"}.get(value)
    return flipped or (str(int(value) + 1) if value.isdigit() else value + "x")


def _xml_mutations(data: bytes) -> Iterator[tuple[Any, str, Callable[[Any], None]]]:
    for index, node in enumerate(etree.fromstring(data).iter()):
        if not isinstance(node.tag, str):
            continue
        tag = etree.QName(node).localname
        for attr, value in node.attrib.items():
            local = etree.QName(attr).localname
            if local not in DERIVED:
                yield (
                    index,
                    f"{tag}@{local}",
                    lambda n, attr=attr, value=value: n.set(attr, _other(value)),
                )
        if node.text and node.text.strip():
            yield index, f"{tag}#text", lambda n: setattr(n, "text", _other(n.text))
        if index:
            yield index, f"-{tag}", lambda n: n.getparent().remove(n)


def package_mutations(data: bytes) -> Iterator[tuple[str, bytes]]:
    """Each element and attribute once per kind of part, then each part dropped or replaced."""
    parts = _parts(data)
    seen: set[str] = set()
    for part, original in parts.items():
        kind = re.sub(r"\d+(?=\.)", "", part)
        if f"{kind} dropped" not in seen:
            seen.add(f"{kind} dropped")
            yield f"{kind} dropped", _package({k: v for k, v in parts.items() if k != part})
        if part.endswith((".xml", ".rels", ".vml")):
            for index, change, apply in _xml_mutations(original):
                label = f"{kind} {change}"
                if label in seen:
                    continue
                seen.add(label)
                tree = etree.fromstring(original)
                apply(list(tree.iter())[index])
                yield label, _package({**parts, part: etree.tostring(tree)})
        elif f"{kind} bytes" not in seen:
            seen.add(f"{kind} bytes")
            yield f"{kind} bytes", _package({**parts, part: original + b"\0"})
    extra = {**parts, "customXml/item9.xml": b"<added/>"}
    yield "customXml/item.xml added", _package(extra)


def pdf_mutations(data: bytes) -> Iterator[tuple[str, bytes]]:
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import (
        BooleanObject,
        ByteStringObject,
        DecodedStreamObject,
        FloatObject,
        IndirectObject,
        NameObject,
        NumberObject,
        StreamObject,
        TextStringObject,
    )

    def places(root: Any) -> Iterator[tuple[list[Any], str]]:
        seen: set[int] = set()
        queue: list[tuple[Any, list[Any], str]] = [(root, [], "")]
        while queue:
            node, path, label = queue.pop(0)
            node = node.get_object()
            if id(node) in seen:
                continue
            seen.add(id(node))
            items = node.items() if isinstance(node, dict) else enumerate(node)
            for key, value in items:
                if key in ("/Parent", "/Prev", "/P", "/Length", "/Filter", "/Count"):
                    continue
                name = f"{label}{key}" if isinstance(node, dict) else f"{label}[]"
                yield [*path, key], name
                if isinstance(value.get_object(), dict | list):
                    queue.append((value, [*path, key], name))

    def change(writer: Any, node: Any, key: Any) -> None:
        value = node[key].get_object()
        if isinstance(value, BooleanObject):
            node[key] = BooleanObject(not value.value)
        elif isinstance(value, NumberObject | FloatObject):
            node[key] = NumberObject(int(value) + 1)
        elif isinstance(value, NameObject):
            node[key] = NameObject(value + "x")
        elif isinstance(value, TextStringObject | ByteStringObject):
            node[key] = TextStringObject(str(value) + "x")
        elif isinstance(value, StreamObject):
            replaced = DecodedStreamObject()
            replaced.update(
                {k: v for k, v in value.items() if k not in ("/Filter", "/DecodeParms", "/Length")}
            )
            replaced.set_data(value.get_data() + b" ")
            writer._replace_object(value.indirect_reference, replaced)
        else:
            del node[key]

    seen: set[str] = set()
    for path, label in list(places(PdfReader(io.BytesIO(data)).trailer)):
        if label in seen or label in ("/Size", "/ID") or label.startswith("/ID"):
            continue
        seen.add(label)
        writer = PdfWriter(clone_from=PdfReader(io.BytesIO(data)))
        node: Any = {"/Root": writer.root_object, "/Info": writer._info}
        for key in path[:-1]:
            node = node[key]
            node = node.get_object() if isinstance(node, IndirectObject) else node
        if len(path) > 1:
            change(writer, node, path[-1])
            out = io.BytesIO()
            writer.write(out)
            yield label, out.getvalue()


# The changes the comparison was first seen to miss (batch 43) and Bug 66 in #1609, by the name a
# person would give them. The sweeps below cover the same parts without saying what is lost.
SHEET = "xl/worksheets/sheet2.xml"
NAMED: dict[str, dict[str, tuple[str, str, str]]] = {
    "xlsx": {
        "sheet protection removed": (SHEET, r"<sheetProtection[^>]*/>", ""),
        "date system changed": (
            "xl/workbook.xml",
            r"<workbookPr\s*/>",
            '<workbookPr date1904="1"/>',
        ),
        "header text changed": (SHEET, "Confidential", "Public"),
        "theme colour changed": ("xl/theme/theme1.xml", "4F81BD", "FF0000"),
        "zeros hidden": (SHEET, 'showZeros="1"', 'showZeros="0"'),
        "zoom changed": (SHEET, 'zoomScale="100"', 'zoomScale="40"'),
        "gridlines hidden": (SHEET, 'showGridLines="1"', 'showGridLines="0"'),
        "printed gridlines dropped": (SHEET, 'gridLines="1"', 'gridLines="0"'),
        "row break moved": (SHEET, 'brk id="2"', 'brk id="3"'),
        "ignored errors added": (
            SHEET,
            "</headerFooter>",
            '</headerFooter><ignoredErrors><ignoredError sqref="A2" '
            'numberStoredAsText="1"/></ignoredErrors>',
        ),
        "active tab changed": ("xl/workbook.xml", 'activeTab="0"', 'activeTab="1"'),
        "document title changed": ("docProps/core.xml", "Q3", "Q4"),
    },
    "docx": {
        "track changes turned on": (
            "word/settings.xml",
            r"(<w:settings[^>]*>)",
            r"\1<w:trackRevisions/>",
        ),
        "theme colour changed": ("word/theme/theme1.xml", "4F81BD", "FF0000"),
        "font table changed": ("word/fontTable.xml", "Calibri", "Arial"),
        "document title changed": ("docProps/core.xml", "Q3", "Q4"),
    },
}

Mutations = Callable[[bytes], Iterator[tuple[str, bytes]]]
FORMATS: dict[str, tuple[Callable[[], bytes], Mutations, Check]] = {
    "docx": (document, package_mutations, _word_reports),
    "pdf": (pdf, pdf_mutations, _pdf_reports),
    "pptx": (deck, package_mutations, _slides_report),
    "xlsx": (workbook, package_mutations, _excel_reports),
}


def _missed(kind: str) -> list[str]:
    build, mutations, check = FORMATS[kind]
    original = build()
    assert _misses(check, original, original), "an unchanged file has to be clean"
    named = (
        (f"case: {name}", _sub(original, *change)) for name, change in NAMED.get(kind, {}).items()
    )
    changed = (*named, *mutations(original))
    return sorted(label for label, data in changed if _misses(check, original, data))


def _listed() -> dict[str, list[str]]:
    gaps: dict[str, list[str]] = json.loads(GAPS.read_text(encoding="utf-8"))
    return gaps


@pytest.mark.parametrize("kind", sorted(FORMATS))
def test_only_the_listed_changes_go_unreported(kind: str) -> None:
    missed = _missed(kind)
    if os.environ.get("UPDATE_EDIT_CHECK_GAPS"):
        gaps = {**_listed(), kind: missed}
        GAPS.write_text(json.dumps(gaps, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    listed = _listed()[kind]
    assert sorted(set(missed) - set(listed)) == [], "new blind spots in the edit check"
    assert sorted(set(listed) - set(missed)) == [], "reported now: take them off the list"


def test_the_list_of_gaps_only_gets_shorter() -> None:
    limit = json.loads(BUDGET.read_text(encoding="utf-8"))["edit_check_gaps"]
    assert sum(map(len, _listed().values())) == limit, "lower the budget with the list"

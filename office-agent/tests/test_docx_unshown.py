"""ReadDocument's markdown has no form for an equation, SmartArt, a chart or a drawn shape; the
note after it names each so the model knows they are there and where editing them is explained."""

from __future__ import annotations

import io
from typing import Any

from docx import Document
from docx.oxml import parse_xml
from PIL import Image

from coscribe.tools.office.docx._unshown import unshown_objects

_W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def _add(document: Any, inner: str, *namespaces: str) -> None:
    declared = " ".join(f'xmlns:{p}="{uri}"' for p, uri in (n.split("=", 1) for n in namespaces))
    document.element.body.insert(0, parse_xml(f'<w:p xmlns:w="{_W}" {declared}>{inner}</w:p>'))


_M = "m=http://schemas.openxmlformats.org/officeDocument/2006/math"
_DGM = "dgm=http://schemas.openxmlformats.org/drawingml/2006/diagram"
_C = "c=http://schemas.openxmlformats.org/drawingml/2006/chart"
_WPS = "wps=http://schemas.microsoft.com/office/word/2010/wordprocessingShape"


def test_a_plain_document_gets_no_note() -> None:
    document = Document()
    document.add_paragraph("Words only.")
    assert unshown_objects(document) == ""


def test_each_kind_is_counted_and_named() -> None:
    document = Document()
    _add(document, "<m:oMath><m:r><m:t>y=</m:t></m:r></m:oMath>", _M)
    _add(
        document,
        "<m:oMath><m:r><m:t>x</m:t></m:r><m:f><m:num><m:oMath><m:r><m:t>1</m:t></m:r>"
        "</m:oMath></m:num></m:f></m:oMath>",
        _M,
    )
    _add(document, "<dgm:relIds/>", _DGM)
    _add(document, "<c:chart/><c:chart/>", _C)
    _add(document, "<wps:wsp/>", _WPS)

    note = unshown_objects(document)

    assert note.startswith("\n\nNot in the text above: 2 equations (")
    assert '"y="' in note and '"x1"' in note
    assert "1 SmartArt graphic;" in note
    assert "2 charts;" in note
    assert "1 drawn shape or text box." in note
    assert '"Word Documents" skill' in note


def test_one_of_each_is_singular_and_an_empty_equation_shows_no_text() -> None:
    document = Document()
    _add(document, "<m:oMath/>", _M)
    _add(document, "<dgm:relIds/><dgm:relIds/>", _DGM)
    _add(document, "<c:chart/>", _C)
    _add(document, "<wps:wsp/><wps:wsp/>", _WPS)

    note = unshown_objects(document)

    assert "Not in the text above: 1 equation; 2 SmartArt graphics; 1 chart; 2 drawn shapes" in note


def test_a_picture_gets_only_the_pointer_and_a_floating_one_is_named() -> None:
    picture = io.BytesIO()
    Image.new("RGB", (20, 20), "red").save(picture, format="PNG")
    document = Document()
    document.add_picture(picture)

    inline = unshown_objects(document)
    assert inline.startswith("\n\nBefore cropping") and "Not in the text above" not in inline

    graphic = document.element.body.xpath(".//wp:inline")[0]
    anchor = parse_xml(
        '<wp:anchor xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/'
        'wordprocessingDrawing"/>'
    )
    for child in list(graphic):
        anchor.append(child)
    graphic.getparent().replace(graphic, anchor)

    assert "Not in the text above: 1 floating picture." in unshown_objects(document)


def test_a_long_document_keeps_its_note_after_the_cut(tmp_path: Any) -> None:
    from coscribe.tools.office.docx import DocxToolkit

    document = Document()
    for _ in range(3000):
        document.add_paragraph(
            "A long line of ordinary words to fill the document well past the cap."
        )
    _add(document, "<m:oMath><m:r><m:t>y=</m:t></m:r></m:oMath>", _M)
    document.save(str(tmp_path / "long.docx"))

    text = DocxToolkit(tmp_path).read_docx("long.docx")

    assert "[Showing the first" in text
    assert text.rstrip().endswith("which a script must match.")
    assert 'Not in the text above: 1 equation ("y=")' in text

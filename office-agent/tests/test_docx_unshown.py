"""What ReadDocument's markdown has no form for. An equation, SmartArt, a chart or a drawn shape is
named in a note after it. A place to fill in is shown with its address, and `fill` stores each
answer there the way Word does and changes nothing else."""

from __future__ import annotations

import io
from pathlib import Path
from typing import Any

import pytest
from docx import Document
from docx.oxml import parse_xml
from docx.oxml.ns import qn
from PIL import Image

from coscribe.tools.office.document_tools import build_document_tools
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


_NS = (
    'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
    'xmlns:w14="http://schemas.microsoft.com/office/word/2010/wordml" '
    'xmlns:w15="http://schemas.microsoft.com/office/word/2012/wordml" '
    'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" '
    'xmlns:wps="http://schemas.microsoft.com/office/word/2010/wordprocessingShape"'
)
_PROMPT = '<w:r><w:rPr><w:rStyle w:val="Hint"/><w:b/></w:rPr><w:t>Click here</w:t></w:r>'
_W14 = "{http://schemas.microsoft.com/office/word/2010/wordml}"


def _control(properties: str, content: str = _PROMPT) -> str:
    return f"<w:sdt><w:sdtPr>{properties}</w:sdtPr><w:sdtContent>{content}</w:sdtContent></w:sdt>"


def _box(font: str = "", code: str = "2612", *, on: bool = False) -> str:
    states = f'<w14:checkedState w14:val="{code}" w14:font="{font}"/>' if font else ""
    return _control(
        f'<w14:checkbox><w14:checked w14:val="{int(on)}"/>{states}</w14:checkbox>',
        f"<w:r><w:rPr><w:sz w:val='30'/></w:rPr><w:t>{'☒' if on else '☐'}</w:t></w:r>",
    )


def _older(data: str, kind: str, result: str | None = None) -> str:
    """A form field of Word 97 to 2003, as Word writes it."""
    shown = (
        ""
        if result is None
        else '<w:r><w:fldChar w:fldCharType="separate"/></w:r><w:r><w:rPr><w:i/></w:rPr>'
        f"<w:t>{result}</w:t></w:r>"
    )
    return (
        f'<w:r><w:fldChar w:fldCharType="begin"><w:ffData>{data}</w:ffData></w:fldChar></w:r>'
        f"<w:r><w:instrText> {kind} </w:instrText></w:r>{shown}"
        '<w:r><w:fldChar w:fldCharType="end"/></w:r>'
    )


def _form(folder: Path, *paragraphs: str, blocks: str = "") -> dict[str, Any]:
    document = Document()
    hint = document.styles.add_style("Hint", 2)
    hint.name = "Placeholder Text"
    body = document.element.body
    for inner in paragraphs:
        body.insert(len(body) - 1, parse_xml(f"<w:p {_NS}><w:r><w:t>Q: </w:t></w:r>{inner}</w:p>"))
    if blocks:
        for block in list(parse_xml(f"<w:body {_NS}>{blocks}</w:body>")):
            body.insert(len(body) - 1, block)
    document.save(str(folder / "form.docx"))
    return {tool.__name__: tool for tool in build_document_tools(folder)}  # type: ignore[attr-defined]


def _fill(tools: dict[str, Any], *fills: dict[str, str]) -> list[str]:
    done = tools["EditDocumentStructure"](
        path="form.docx", operations=[{"op": "fill", **fill} for fill in fills]
    )["done"]
    assert isinstance(done, list)
    return done


def _body(folder: Path) -> Any:
    return Document(str(folder / "form.docx")).element.body


def _ids(text: str) -> str:
    """What Read says before its notes."""
    return text.split("\n\nThis document has places to fill in")[0]


def test_read_shows_every_place_with_its_address(tmp_path: Path) -> None:
    choices = '<w:listItem w:displayText="North" w:value="1"/><w:listItem w:value="South"/>'
    tools = _form(
        tmp_path,
        _box(),
        _box(on=True),
        _control('<w:alias w:val="Name"/><w:showingPlcHdr/>'),
        _control("<w:text/>", "<w:r><w:t>Ada</w:t></w:r>"),
        _control(f"<w:showingPlcHdr/><w:dropDownList>{choices}</w:dropDownList>"),
        _control('<w:lock w:val="sdtContentLocked"/><w:showingPlcHdr/>'),
        _older('<w:name w:val="T1"/><w:textInput/>', "FORMTEXT", "\u2002\u2002"),
        _older('<w:checkBox><w:default w:val="1"/></w:checkBox>', "FORMCHECKBOX"),
        blocks="<w:tbl><w:tblPr/><w:tblGrid><w:gridCol/><w:gridCol/><w:gridCol/></w:tblGrid><w:tr>"
        '<w:tc><w:tcPr><w:gridSpan w:val="2"/></w:tcPr><w:p><w:r><w:t>Cost</w:t></w:r></w:p></w:tc>'
        "<w:tc><w:p/></w:tc></w:tr></w:tbl>",
    )

    read = tools["ReadDocument"](path="form.docx")

    lines = [line for line in _ids(read).splitlines() if line.startswith(("Q:", "| Cost"))]
    assert lines == [
        "Q: ☐[f1]",
        "Q: ☒[f2]",
        "Q: [f3 prompt: Click here]",
        "Q: Ada[f4]",
        "Q: [f5 list prompt: Click here; choices: North / South]",
        "Q: [f6 locked prompt: Click here]",
        "Q: [f7 empty]",
        "Q: ☒[f8]",
        "| Cost | | [t1.r1.c3] |",
    ]
    assert '{"op": "fill", "place": "f1", "value": "checked"}' in read


def test_a_document_without_places_reads_as_before(tmp_path: Path) -> None:
    row = "<w:tc><w:p><w:r><w:t>x</w:t></w:r></w:p></w:tc>"
    grid = "<w:tblPr/><w:tblGrid><w:gridCol/><w:gridCol/><w:gridCol/></w:tblGrid>"
    # One hole in a table of data is no question.
    table = f"<w:tbl>{grid}<w:tr><w:tc><w:p/></w:tc>{row * 2}</w:tr><w:tr>{row * 3}</w:tr></w:tbl>"
    google = _control('<w:tag w:val="goog_rdk_1"/>', "<w:r><w:t>plain</w:t></w:r>")
    tools = _form(tmp_path, google, blocks=table)

    read = tools["ReadDocument"](path="form.docx")

    assert "Q: plain" in read and "fill" not in read and "[" not in read


@pytest.mark.parametrize(
    ("font", "code", "stored"),
    [
        ("", "", ("t", "☒", "MS Gothic")),
        ("Segoe UI Symbol", "2611", ("t", "☑", "Segoe UI Symbol")),
        ("Wingdings", "00FE", ("sym", "F0FE", "Wingdings")),
    ],
)
def test_a_check_box_gets_its_own_sign(
    tmp_path: Path, font: str, code: str, stored: tuple[str, str, str]
) -> None:
    tools = _form(tmp_path, _box(font, code), _box(on=True))

    _fill(tools, {"place": "f1", "value": "checked"}, {"place": "f2", "value": "unchecked"})

    first, second = _body(tmp_path).iter(qn("w:sdt"))
    kind, sign, look = stored
    node = next(first.iter(qn(f"w:{kind}")))
    assert (node.text or node.get(qn("w:char"))) == sign
    fonts = node.getparent().find(f"{qn('w:rPr')}/{qn('w:rFonts')}").get(qn("w:ascii"))
    assert look == (fonts if kind == "t" else node.get(qn("w:font")))
    assert next(node.getparent().iter(qn("w:sz"))).get(qn("w:val")) == "30"
    assert next(first.iter(_W14 + "checked")).get(_W14 + "val") == "1"
    assert next(second.iter(_W14 + "checked")).get(_W14 + "val") == "0"
    assert next(second.iter(qn("w:t"))).text == "☐"
    assert "☒[f1]" in (read := tools["ReadDocument"](path="form.docx")) and "☐[f2]" in read


def test_controls_store_the_answer_and_lose_the_prompt(tmp_path: Path) -> None:
    shown = "<w:showingPlcHdr/>"
    day = '<w:dateFormat w:val="{}"/><w:lid w:val="{}"/>'
    chinese = day.format("yyyy'年'M'月'd'日'", "zh-CN")
    choices = '<w:listItem w:displayText="North" w:value="1"/><w:listItem w:displayText="Up"/>'
    tools = _form(
        tmp_path,
        _control(f"<w:rPr><w:i/></w:rPr>{shown}<w:text/>"),
        _control(shown),
        _control(f"{shown}<w:dropDownList>{choices}</w:dropDownList>"),
        _control(f"{shown}<w:comboBox>{choices}</w:comboBox>"),
        _control(f"{shown}<w:date>{day.format('dddd, MMMM d, yyyy', 'en-US')}</w:date>"),
        _control(f"{shown}<w:date>{day.format('d MMMM yyyy', 'fr-FR')}</w:date>"),
        _control(f"{shown}<w:date>{chinese}</w:date>"),
    )

    done = _fill(
        tools,
        *({"place": f"f{n}", "value": v} for n, v in enumerate(("Ada", "two\nlines"), 1)),
        {"place": "f3", "value": "north"},
        {"place": "f4", "value": "elsewhere"},
        *({"place": f"f{n}", "value": "2026-03-04"} for n in (5, 6, 7)),
    )

    controls = list(_body(tmp_path).iter(qn("w:sdt")))
    text = ["".join(t.text for t in c.iter(qn("w:t"))) for c in controls]
    days = ["Wednesday, March 4, 2026", "2026-03-04", "2026年3月4日"]
    assert text == ["Ada", "twolines", "North", "elsewhere", *days]
    assert not [c for c in controls if next(c.iter(qn("w:showingPlcHdr"), qn("w:rStyle")), None)]
    looks = [c.find(f"{qn('w:sdtContent')}/{qn('w:r')}/{qn('w:rPr')}")[0].tag for c in controls[:2]]
    assert looks == [qn("w:i"), qn("w:b")]
    assert next(controls[1].iter(qn("w:br"))) is not None
    assert next(controls[2].iter(qn("w:dropDownList"))).get(qn("w:lastValue")) == "1"
    assert next(controls[4].iter(qn("w:date"))).get(qn("w:fullDate")) == "2026-03-04T00:00:00Z"
    assert done[0] == "operation 1 (fill): f1 (text field): Ada (line 'Q: Ada')"


def test_older_form_fields_keep_their_marks(tmp_path: Path) -> None:
    entries = '<w:listEntry w:val="Red"/><w:listEntry w:val="Blue"/>'
    tools = _form(
        tmp_path,
        _older('<w:name w:val="A"/><w:textInput/>', "FORMTEXT", "\u2002\u2002"),
        _older('<w:textInput><w:format w:val="UPPERCASE"/></w:textInput>', "FORMTEXT"),
        _older('<w:checkBox><w:default w:val="0"/></w:checkBox>', "FORMCHECKBOX"),
        _older(f"<w:ddList>{entries}</w:ddList>", "FORMDROPDOWN"),
    )

    values = ("Ada", "abc", "checked", "Blue")
    _fill(tools, *({"place": f"f{n}", "value": v} for n, v in enumerate(values, 1)))

    first, second, box, chooser = [
        p for p in _body(tmp_path).iter(qn("w:p")) if p.find(f".//{qn('w:ffData')}") is not None
    ]
    for paragraph, answer in ((first, "Ada"), (second, "ABC")):
        kinds = [
            node.get(qn("w:fldCharType")) or node.text
            for node in paragraph.iter(qn("w:fldChar"), qn("w:t"))
        ]
        assert kinds == ["Q: ", "begin", "separate", answer, "end"]
    assert next(first.iter(qn("w:i"))) is not None
    assert next(box.iter(qn("w:checked"))).get(qn("w:val")) == "1"
    assert next(chooser.iter(qn("w:result"))).get(qn("w:val")) == "1"
    read = tools["ReadDocument"](path="form.docx")
    assert "*Ada*[f1]" in read and "Blue[f4 list; choices: Red / Blue]" in read


def test_an_older_field_that_holds_an_answer(tmp_path: Path) -> None:
    entries = '<w:result w:val="0"/><w:listEntry w:val="Red"/><w:listEntry w:val="Blue"/>'
    answer = _older("<w:textInput/>", "FORMTEXT", "A</w:t><w:tab/><w:t>B")
    tools = _form(
        tmp_path, _older(f"<w:ddList>{entries}</w:ddList>", "FORMDROPDOWN", "Red"), answer
    )

    for place, value, old in (("f1", "Blue", "Red"), ("f2", "C", "A B")):
        with pytest.raises(ValueError, match="already says"):
            _fill(tools, {"place": place, "value": value, "old": old.replace(" ", "")[:2] + "x"})
        _fill(tools, {"place": place, "value": value, "old": old})

    drawn, text = [
        p for p in _body(tmp_path).iter(qn("w:p")) if p.find(f".//{qn('w:ffData')}") is not None
    ]
    # The words some programs keep beside the number change with it.
    assert next(drawn.iter(qn("w:result"))).get(qn("w:val")) == "1"
    assert ["".join(t.text for t in p.iter(qn("w:t"))) for p in (drawn, text)] == [
        "Q: Blue",
        "Q: C",
    ]


@pytest.mark.parametrize(
    ("kind", "picture", "value", "shown"),
    [
        ("number", "0.00", "8", "8.00"),
        ("number", "#,##0", "1234.5", "1,235"),
        ("number", "$#,##0.00;($#,##0.00)", "$1,234.5", "$1,234.50"),
        ("number", "$#,##0.00;($#,##0.00)", "-5", "($5.00)"),
        ("number", "0%", "8%", "8%"),
        ("number", "0.00%", "0.5", None),
        ("number", "", "8 units", "8 units"),
        ("number", "0.00", "1,5", None),
        ("number", "#.##0,00", "8", None),
        ("date", "MMMM d, yyyy", "2026-03-04", "March 4, 2026"),
        ("date", "M/d/yyyy", "tomorrow", None),
        ("date", "h:mm am/pm", "2026-03-04", None),
        ("regular", "Title case", "o'neil and son", "O'neil And Son"),
        ("regular", "TITLE CASE", "ADA McLeod", "Ada Mcleod"),
    ],
)
def test_an_older_field_shows_an_answer_in_its_format(
    tmp_path: Path, kind: str, picture: str, value: str, shown: str | None
) -> None:
    form = f'<w:type w:val="{kind}"/><w:format w:val="{picture}"/>'
    tools = _form(tmp_path, _older(f"<w:textInput>{form}</w:textInput>", "FORMTEXT", ""))
    if shown is None:
        with pytest.raises(
            ValueError, match="takes a number|with its sign|can't be filled here|YYYY-MM-DD"
        ):
            _fill(tools, {"place": "f1", "value": value})
        return
    assert f"f1 (text field): {shown} " in _fill(tools, {"place": "f1", "value": value})[0]
    assert f"Q: {shown}" in Document(str(tmp_path / "form.docx")).paragraphs[0].text


def test_a_place_that_an_earlier_operation_removed_is_refused(tmp_path: Path) -> None:
    title = '<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>Old part</w:t></w:r></w:p>'
    lines = f"<w:p><w:r><w:t>Why:</w:t></w:r></w:p><w:p/><w:p>{_box()}</w:p>{_TABLE}"
    tools = _form(tmp_path, blocks=title + lines)
    before = (tmp_path / "form.docx").read_bytes()
    for fill in ({"after": "Why:"}, {"place": "f1"}, {"place": "t1.r2.c2"}):
        with pytest.raises(ValueError, match="removed the place to fill"):
            tools["EditDocumentStructure"](
                path="form.docx",
                operations=[
                    {"op": "delete_section", "section": "Old part"},
                    {"op": "fill", "value": "checked", **fill},
                ],
            )
    assert (tmp_path / "form.docx").read_bytes() == before


def test_an_answer_of_several_lines_stays_in_its_section(tmp_path: Path) -> None:
    section = '<w:sectPr><w:cols w:num="2"/></w:sectPr>'
    tools = _form(
        tmp_path,
        blocks=f"<w:p><w:r><w:t>Why:</w:t></w:r></w:p><w:p><w:pPr>{section}</w:pPr></w:p>",
    )
    _fill(tools, {"after": "Why:", "value": "a\nb\nc"})
    ends = {
        p.text: p._p.find(f"{qn('w:pPr')}/{qn('w:sectPr')}") is not None
        for p in Document(str(tmp_path / "form.docx")).paragraphs
    }
    assert ends == {"Why:": False, "a": False, "b": False, "c": True}


def test_a_group_leaves_its_controls_open_but_not_a_lock_around_it(tmp_path: Path) -> None:
    group = _control('<w:lock w:val="contentLocked"/><w:group/>', _box())
    tools = _form(tmp_path, group, _control('<w:lock w:val="contentLocked"/>', group))
    _fill(tools, {"place": "f1", "value": "checked"})
    with pytest.raises(ValueError, match="locked content control"):
        _fill(tools, {"place": "f2", "value": "checked"})


@pytest.mark.parametrize("answer", ["<w:drawing/>", '<w:sym w:font="Wingdings" w:char="F0FE"/>'])
def test_a_control_that_holds_no_words_is_not_empty(tmp_path: Path, answer: str) -> None:
    from coscribe.tools.office.docx._form import fields

    _form(tmp_path, _control("", f"<w:r>{answer}</w:r>"), _older("<w:textInput/>", "FORMTEXT", ""))
    root = Document(str(tmp_path / "form.docx")).element.body

    (older,) = fields(root)
    assert older.prompt
    next(root.iter(qn("w:fldChar"))).getparent().getnext().getnext().getnext().append(
        parse_xml(f"<w:body {_NS}>{answer}</w:body>")[0]
    )
    assert not fields(root)[0].prompt


def test_a_field_in_a_text_box_is_filled_in_both_copies(tmp_path: Path) -> None:
    held = f"<w:txbxContent><w:p>{_control('<w:showingPlcHdr/>')}</w:p></w:txbxContent>"
    box = (
        '<w:r><mc:AlternateContent><mc:Choice Requires="wps"><w:drawing>'
        f"<wps:txbx>{held}</wps:txbx></w:drawing></mc:Choice>"
        f"<mc:Fallback><w:pict>{held}</w:pict></mc:Fallback></mc:AlternateContent></w:r>"
    )
    from coscribe.tools.office.docx._fill import Form
    from coscribe.tools.office.docx._form import fields

    _form(tmp_path, box)
    document = Document(str(tmp_path / "form.docx"))
    assert [one.id for one in fields(document.element.body)] == ["f1"]

    # A read shows the copy for older programs, so the address has to be there too.
    tools = {tool.__name__: tool for tool in build_document_tools(tmp_path)}
    assert "[f1 prompt: Click here]" in tools["ReadDocument"](path="form.docx")

    Form(document).bind({"op": "fill", "place": "f1", "value": "Ada"}, "")()

    words = [t.text for t in document.element.body.iter(qn("w:t"))]
    assert words == ["Q: ", "Ada", "Ada"]


_TABLE = (
    "<w:tbl><w:tblPr/><w:tblGrid><w:gridCol/><w:gridCol/></w:tblGrid><w:tr>"
    "<w:tc><w:p><w:r><w:t>Item</w:t></w:r></w:p></w:tc>"
    "<w:tc><w:p><w:r><w:t>Cost</w:t></w:r></w:p></w:tc></w:tr><w:tr>"
    "<w:tc><w:p><w:r><w:rPr><w:b/></w:rPr><w:t>Old </w:t></w:r><w:r><w:t>name</w:t></w:r>"
    '</w:p></w:tc><w:tc><w:p><w:pPr><w:jc w:val="right"/><w:rPr><w:i/></w:rPr></w:pPr></w:p>'
    "</w:tc></w:tr></w:tbl>"
)


def test_cells_and_empty_lines(tmp_path: Path) -> None:
    line = (
        "<w:p><w:r><w:t>Summary:</w:t></w:r></w:p><w:p><w:pPr><w:rPr><w:i/></w:rPr></w:pPr></w:p>"
    )
    tools = _form(tmp_path, blocks=line + _TABLE)

    done = _fill(
        tools,
        {"place": "t1.r2.c1", "value": "New name", "old": "Old name"},
        {"place": "t1.r2.c2", "value": "$5\nper day"},
        {"after": "Summary:", "value": "Done."},
    )

    document = Document(str(tmp_path / "form.docx"))
    cells = document.tables[0].rows[1].cells
    assert [cell.text for cell in cells] == ["New name", "$5\nper day"]
    assert cells[0].paragraphs[0].runs[0].bold
    # As Word does for typed text: the look of the empty paragraph.
    assert [p.runs[0].italic for p in cells[1].paragraphs] == [True, True]
    assert len({p.alignment for p in cells[1].paragraphs}) == 1
    assert [p.text for p in document.paragraphs] == ["Summary:", "Done."]
    assert document.paragraphs[1].runs[0].italic
    assert done[1].endswith("t1.r2.c2: $5 per day (row 'New name', column 'Cost')")


_LOCKED = '<w:alias w:val="Total"/><w:lock w:val="contentLocked"/>'


@pytest.mark.parametrize(
    ("inner", "fill", "said"),
    [
        (_control(_LOCKED), {"place": "f1"}, "'Total'.*its content is locked"),
        (_control(_LOCKED, _box()), {"place": "f1"}, "locked content control .'Total'"),
        (
            _control('<w:dataBinding w:xpath="/a" w:storeItemID="{1}"/>'),
            {"place": "f1"},
            "kept in the file's own data",
        ),
        (
            _control(
                '<w15:repeatingSection/><w15:dataBinding w:xpath="/a" w:storeItemID="{1}"/>',
                _control("<w:showingPlcHdr/>"),
            ),
            {"place": "f1"},
            "kept in the file's own data",
        ),
        (
            _older('<w:name w:val="N"/><w:enabled w:val="0"/><w:textInput/>', "FORMTEXT", ""),
            {"place": "f1"},
            "'N'.*switched it off",
        ),
        (
            _older('<w:textInput><w:maxLength w:val="2"/></w:textInput>', "FORMTEXT", ""),
            {"place": "f1", "value": "abc"},
            "2 characters at most",
        ),
        (_box(), {"place": "f1", "value": "yes"}, "checked or unchecked"),
        (_control("<w:showingPlcHdr/><w:text/>"), {"place": "f1", "value": "a\nb"}, "one line"),
        (_control("<w:showingPlcHdr/><w:date/>"), {"place": "f1", "value": "May"}, "YYYY-MM-DD"),
        (_control("<w:text/>"), {"place": "f1"}, "already says 'Click here'"),
        (
            _control('<w:dropDownList><w:listItem w:value="Red"/></w:dropDownList>'),
            {"place": "f1", "value": "Green", "old": "Click here"},
            "choices: Red",
        ),
        (_control("<w:dropDownList/>"), {"place": "f1"}, "already says 'Click here'"),
        ("", {"place": "f9"}, "no place 'f9'"),
        ("", {"place": "t1.r1.c1"}, "already says 'Item'"),
        ("", {"after": "Q:"}, "no empty line follows"),
        ("", {"place": "f1", "after": "Q:"}, "exactly one of place, after"),
        ("", {"place": "f1", "value": " "}, "value is empty"),
    ],
)
def test_what_word_would_not_take_is_refused(
    tmp_path: Path, inner: str, fill: dict[str, str], said: str
) -> None:
    tools = _form(tmp_path, inner, blocks=_TABLE)
    before = (tmp_path / "form.docx").read_bytes()

    with pytest.raises(ValueError, match=said):
        # An answer that would be right is not kept either.
        _fill(tools, {"place": "t1.r2.c2", "value": "5"}, {"value": "x", **fill})

    assert (tmp_path / "form.docx").read_bytes() == before


def test_a_place_is_filled_once_and_never_as_a_tracked_change(tmp_path: Path) -> None:
    tools = _form(tmp_path, _box())
    fill = {"op": "fill", "place": "f1", "value": "checked"}
    with pytest.raises(ValueError, match="filled twice"):
        _fill(tools, fill, fill)
    with pytest.raises(ValueError, match="can't be tracked"):
        tools["EditDocumentStructure"](path="form.docx", operations=[fill], track_changes=True)


@pytest.mark.parametrize(("edit", "open_"), [("forms", ["f1"]), ("readOnly", []), ("comments", [])])
def test_a_protected_document_takes_only_what_word_allows(
    tmp_path: Path, edit: str, open_: list[str]
) -> None:
    tools = _form(tmp_path, _box(), blocks=_TABLE)
    document = Document(str(tmp_path / "form.docx"))
    document.settings.element.insert(
        0, parse_xml(f'<w:documentProtection {_NS} w:edit="{edit}" w:enforcement="1"/>')
    )
    document.save(str(tmp_path / "form.docx"))
    for place, value in (("f1", "checked"), ("t1.r2.c2", "5")):
        if place in open_:
            _fill(tools, {"place": place, "value": value})
        else:
            with pytest.raises(ValueError, match="protected"):
                _fill(tools, {"place": place, "value": value})


@pytest.mark.parametrize("flag", ["true", "on"])
def test_registered_fill_and_copy_respect_word_protection_flags(tmp_path: Path, flag: str) -> None:
    from coscribe_docx import EditRefused, FormAnswer, fill_copy, inspect_form_file

    from coscribe.tools.office.docx._fill import Form

    named = _box().replace("<w:sdtPr>", '<w:sdtPr><w:alias w:val="Contact"/>')
    _form(tmp_path, named)
    doc = Document(str(tmp_path / "form.docx"))
    lock = parse_xml(f'<w:documentProtection {_NS} w:edit="readOnly" w:enforcement="{flag}"/>')
    doc.settings.element.insert(0, lock)
    with pytest.raises(ValueError, match="protected"):
        Form(doc).bind({"place": "f1", "value": "checked"}, "Fill")

    # Word's default edit mode is none. Preserve the app's interpretation but
    # refuse either enforced document on the strict copy path.
    for mode in ("readOnly", "none"):
        if mode == "none":
            del lock.attrib[qn("w:edit")]
        assert Form(doc).protection == mode
        path, target = tmp_path / f"{mode}.docx", tmp_path / "answer.docx"
        doc.save(str(path))
        original = path.read_bytes()
        page = inspect_form_file(path)
        with pytest.raises(EditRefused, match="Contact.*protected"):
            fill_copy(path, target, page.revision, [FormAnswer("Contact", False, True)])
        assert not target.exists() and path.read_bytes() == original


def test_nothing_else_changes_and_addresses_hold_after_an_insert(tmp_path: Path) -> None:
    tools = _form(tmp_path, _box(), _control("<w:showingPlcHdr/>"), blocks=_TABLE)
    before = [p.text for p in Document(str(tmp_path / "form.docx")).paragraphs]

    # The addresses are those of the file as it was read, whatever this call puts before them.
    tools["EditDocumentStructure"](
        path="form.docx",
        operations=[
            {"op": "insert", "after": "Q: ☐", "content": "| a | b |\n| --- | --- |\n| c | d |"},
            {"op": "fill", "place": "t1.r2.c2", "value": "5"},
        ],
    )

    document = Document(str(tmp_path / "form.docx"))
    assert [t.rows[1].cells[1].text for t in document.tables] == ["d", "5"]
    assert [p.text for p in document.paragraphs if p.text] == [t for t in before if t]

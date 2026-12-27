"""Grep searches every format and keeps each file's own unit of navigation."""

from pathlib import Path

import pytest

from coscribe.tools import build_file_tools


def _search(root: Path, *allowed: Path):
    return next(
        tool for tool in build_file_tools(root, extra_readable=allowed) if tool.__name__ == "Grep"
    )


def test_search_reports_locations_across_office_formats(tmp_path: Path) -> None:
    from docx import Document
    from openpyxl import Workbook
    from pptx import Presentation
    from reportlab.pdfgen.canvas import Canvas

    doc = Document()
    doc.add_paragraph("Terms")
    doc.add_paragraph("Automatic Renewal")
    doc.add_table(rows=1, cols=1).cell(0, 0).text = "renewal date"
    doc.save(tmp_path / "agreement.docx")

    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    sheet.title = "报价"
    sheet["B4"] = "Automatic renewal"
    workbook.save(tmp_path / "pricing.xlsx")

    deck = Presentation()
    deck.slides.add_slide(deck.slide_layouts[0])
    slide = deck.slides.add_slide(deck.slide_layouts[0])
    slide.shapes.title.text = "Automatic renewal"
    deck.save(tmp_path / "summary.pptx")

    pdf = Canvas(str(tmp_path / "appendix.pdf"))
    pdf.drawString(72, 600, "Terms")
    pdf.showPage()
    pdf.drawString(72, 600, "Automatic renewal")
    pdf.save()
    (tmp_path / "broken.docx").write_bytes(b"bad document")

    result = _search(tmp_path)(query="RENEWAL", ignore_case=True)
    assert result["skipped"] == ["broken.docx"]
    assert result["truncated"] is False
    assert [
        {key: value for key, value in match.items() if key != "text"} for match in result["matches"]
    ] == [
        {"path": "agreement.docx", "paragraph": 2},
        {"path": "agreement.docx", "table": 1, "row": 1, "column": 1},
        {"path": "appendix.pdf", "page": 2},
        {"path": "pricing.xlsx", "sheet": "报价", "cell": "B4"},
        {"path": "summary.pptx", "slide": 2},
    ]


def test_search_keeps_extra_folder_paths_and_refuses_outside_workspace(tmp_path: Path) -> None:
    from docx import Document

    root = tmp_path / "workspace"
    shared = tmp_path / "shared"
    shared.mkdir()
    path = shared / "supplier.docx"
    doc = Document()
    doc.add_paragraph("自动续约")
    doc.save(path)
    search = _search(root, shared)
    assert search(query="续约", path=str(shared))["matches"][0]["path"] == str(path.resolve())
    with pytest.raises(PermissionError):
        _search(root)(query="续约", path=str(shared))
    assert search(query="续约", path=str(shared), pattern="*other*")["matches"] == []


def _write_pdf(path: Path, *pages: str) -> None:
    from reportlab.pdfgen.canvas import Canvas

    pdf = Canvas(str(path))
    for text in pages:
        for number, line in enumerate(text.split("\n")):
            pdf.drawString(72, 700 - 20 * number, line)
        pdf.showPage()
    pdf.save()


def test_a_pdf_match_is_its_line_with_the_page(tmp_path: Path) -> None:
    _write_pdf(tmp_path / "a.pdf", "code E-0097 here", "intro\ncode E-12 and E-0194")
    _write_pdf(tmp_path / "b.pdf", "code E-0001 elsewhere")
    grep = _search(tmp_path)

    found = grep(query=r"E-\d{4}\b", path="a.pdf", regex=True)["matches"]

    assert [(m["page"], m["text"]) for m in found] == [
        (1, "code E-0097 here"),
        (2, "code E-12 and E-0194"),
    ]
    assert grep(query=r"E-\d{4}\b", path="a.pdf")["matches"] == []
    with pytest.raises(ValueError, match="Invalid regex"):
        grep(query="(unclosed", regex=True)
    with pytest.raises(PermissionError):
        grep(query="x", path="../outside")


def test_the_output_modes_context_and_paging(tmp_path: Path) -> None:
    from docx import Document

    (tmp_path / "notes.txt").write_text("alpha\nrenewal one\nbeta\nrenewal two\n", "utf-8")
    doc = Document()
    for text in ("Terms", "Renewal is automatic", "Notice"):
        doc.add_paragraph(text)
    doc.save(tmp_path / "terms.docx")
    grep = _search(tmp_path)

    assert grep(query="enewal", output_mode="files_with_matches")["files"] == [
        "notes.txt",
        "terms.docx",
    ]
    assert grep(query="enewal", output_mode="count")["counts"] == [
        {"path": "notes.txt", "count": 2},
        {"path": "terms.docx", "count": 1},
    ]
    [shown] = grep(query="Renewal", pattern="*.docx", context=1)["matches"]
    assert shown == {
        "path": "terms.docx",
        "paragraph": 2,
        "text": "Renewal is automatic",
        "before": ["Terms"],
        "after": ["Notice"],
    }
    first = grep(query="renewal", head_limit=1)
    rest = grep(query="renewal", head_limit=1, offset=1)
    assert [m["line"] for m in first["matches"]] == [2] and first["truncated"]
    assert [m["line"] for m in rest["matches"]] == [4] and not rest["truncated"]
    with pytest.raises(ValueError, match="output_mode"):
        grep(query="x", output_mode="lines")


def test_the_merged_search_tools_run_grep_with_their_arguments(tmp_path: Path) -> None:
    from coscribe.tool_titles import current_tool_name

    _write_pdf(tmp_path / "a.pdf", "Error code 7")
    grep = _search(tmp_path)

    for old in ("SearchPdf", "search_pdf", "SearchDocuments", "search_documents"):
        assert current_tool_name(old) == "Grep"
    found = grep(query="Error code", path=".", pattern="*.pdf", regex=False)["matches"]
    assert [(m["path"], m["page"]) for m in found] == [("a.pdf", 1)]


def test_what_a_limit_leaves_unsearched_is_said_not_paged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from docx import Document

    from coscribe.tools import _office_search

    monkeypatch.setattr(_office_search, "_MAX_FILES", 2)
    monkeypatch.setattr(_office_search, "_MAX_PDF_PAGES", 1)
    for name in ("a", "b", "c"):
        doc = Document()
        doc.add_paragraph("renewal")
        doc.save(tmp_path / f"{name}.docx")
    _write_pdf(tmp_path / "long.pdf", "renewal one", "renewal two")
    grep = _search(tmp_path)

    first = grep(query="renewal", pattern="*.docx", head_limit=1)
    rest = grep(query="renewal", pattern="*.docx", head_limit=1, offset=1)
    assert first["truncated"] and not rest["truncated"]
    assert "not_searched" not in first
    assert rest["files_searched"] == 2 and rest["not_searched"].startswith("c.docx")
    pdf = grep(query="renewal", path="long.pdf")
    assert [m["page"] for m in pdf["matches"]] == [1]
    assert pdf["partly_searched"] == ["long.pdf"]


_WORD = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_NAMES = (
    f'xmlns:w="{_WORD}" xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006"'
    ' xmlns:wps="http://schemas.microsoft.com/office/word/2010/wordprocessingShape"'
    ' xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math"'
)


def _p(text: str) -> str:
    return f"<w:p><w:r><w:t>{text}</w:t></w:r></w:p>"


def _tbl(*rows: str) -> str:
    return f"<w:tbl><w:tblPr/><w:tblGrid/>{''.join(rows)}</w:tbl>"


def _tr(*cells: str) -> str:
    return f"<w:tr>{''.join(cells)}</w:tr>"


def _tc(content: str, look: str = "") -> str:
    return f"<w:tc><w:tcPr>{look}</w:tcPr>{content}</w:tc>"


def _sdt(content: str) -> str:
    return f"<w:sdt><w:sdtPr/><w:sdtContent>{content}</w:sdtContent></w:sdt>"


def _box(content: str) -> str:
    """A text box as Word writes it: a drawing, and an older one with the same text."""
    held = f"<w:txbxContent>{content}</w:txbxContent>"
    return (
        '<w:p><w:r><mc:AlternateContent><mc:Choice Requires="wps"><w:drawing>'
        f"<wps:txbx>{held}</wps:txbx></w:drawing></mc:Choice>"
        f"<mc:Fallback><w:pict>{held}</w:pict></mc:Fallback></mc:AlternateContent></w:r></w:p>"
    )


def _in_table(content: str) -> str:
    return _tbl(_tr(_tc(content), _tc(_p("beside"))))


def _either(shown: str, other: str, needs: str = "wps") -> str:
    """What Word shows and what a program that lacks `needs` shows, or the other way round."""
    return (
        f'<mc:AlternateContent><mc:Choice xmlns:new="urn:new" Requires="{needs}">{shown}'
        f"</mc:Choice><mc:Fallback>{other}</mc:Fallback></mc:AlternateContent>"
    )


_RUN = "<w:r><w:t>{}</w:t></w:r>".format

_HELD = {
    "alternate runs": f"<w:p>{_either(_RUN('7849'), _RUN('old'))}</w:p>",
    "alternate text in a run": f"<w:p><w:r>{_either('<w:t>7849</w:t>', '')}</w:r></w:p>",
    "fallback": f"<w:p>{_either(_RUN('new'), _RUN('7849'), 'new')}</w:p>",
    "nested alternates": f"<w:p>{_either(_either(_RUN('new'), _RUN('7849'), 'new'), '')}</w:p>",
    "paragraph": _p("7849"),
    "control": _sdt(_p("7849")),
    "nested controls": _sdt(_sdt(_p("7849"))),
    "inline control": f"<w:p>{_sdt('<w:r><w:t>7849</w:t></w:r>')}</w:p>",
    "custom xml": f'<w:customXml w:element="x">{_p("7849")}</w:customXml>',
    "inserted": '<w:p><w:ins w:id="1" w:author="A"><w:r><w:t>7849</w:t></w:r></w:ins></w:p>',
    "field": '<w:p><w:fldSimple w:instr="REF x"><w:r><w:t>7849</w:t></w:r></w:fldSimple></w:p>',
    "equation": "<w:p><m:oMath><m:r><m:t>7849</m:t></m:r></m:oMath></w:p>",
    "cell": _in_table(_p("7849")),
    "table control": _sdt(_in_table(_p("7849"))),
    "row control": _tbl(_sdt(_tr(_tc(_p("7849"))))),
    "cell control": _tbl(_tr(_sdt(_tc(_p("7849"))))),
    "control in cell": _in_table(_sdt(_p("7849"))),
    "inner table": _in_table(_in_table(_p("7849")) + _p("")),
    "deep table": _in_table(_p("") + _in_table(_in_table(_p("7849")) + _p("")) + _p("")),
    "merged cell": _tbl(
        _tr(_tc(_p("7849"), '<w:gridSpan w:val="2"/><w:vMerge w:val="restart"/>')),
        _tr(_tc(_p(""), '<w:gridSpan w:val="2"/><w:vMerge/>')),
    ),
    "text box": _box(_p("7849")),
    "table in a text box": _box(_in_table(_p("7849"))),
    "text box in a cell": _in_table(_box(_p("7849"))),
}


def _docx(path: Path, body: str, kind: str = "document") -> Path:
    from io import BytesIO
    from zipfile import ZipFile

    from docx import Document

    plain = BytesIO()
    Document().save(plain)
    with ZipFile(plain) as source, ZipFile(path, "w") as target:
        for name in source.namelist():
            data = source.read(name)
            if name == "word/document.xml":
                data = (
                    f"<w:document {_NAMES}><w:body>{body}<w:sectPr/></w:body></w:document>".encode()
                )
            elif name == "[Content_Types].xml" and kind != "document":
                data = data.replace(
                    b"application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    b"application/vnd.ms-word.document.macroEnabled",
                )
            target.writestr(name, data)
    return path


@pytest.mark.parametrize("held", _HELD)
def test_every_reader_finds_word_text_wherever_it_stands(tmp_path: Path, held: str) -> None:
    from coscribe.runtime_lg.request_check import _word
    from coscribe.tools._compare_documents import compare_files
    from coscribe.tools.office.pptx.engine import source_text

    before = _docx(tmp_path / "a.docx", _p("Total") + _HELD[held])
    after = _docx(tmp_path / "b.docx", _p("Total") + _HELD[held].replace("7849", "8963"))

    (match,) = _search(tmp_path)(query="7849")["matches"]
    assert match["text"] == "7849" and ("paragraph" in match or "table" in match)
    assert source_text(before).split().count("7849") == 1
    assert "\n".join(_word(before)[1]).count("7849") == 1
    result = compare_files(before, after)
    assert (result["added"], result["removed"], result["changed"]) == (0, 0, 1)
    (change,) = result["changes"]
    assert "7849" in change["before"] and "8963" in change["after"]


def test_only_the_shown_branch_of_alternate_text_is_read_in_its_place(tmp_path: Path) -> None:
    alternate = _either(_RUN("7849"), _RUN("7850"))
    _docx(tmp_path / "a.docx", f"<w:p>{_RUN('Total ')}{alternate}{_RUN(' EUR')}</w:p>")
    (match,) = _search(tmp_path)(query="78")["matches"]
    assert match["text"] == "Total 7849 EUR"


def _with_note(path: Path, note: str, kind: str = "footnote") -> Path:
    """A body with two notes, the first of them deleted, and a third that nothing refers to."""
    from zipfile import ZipFile

    mark = f'<w:r><w:{kind}Reference w:id="{{}}"/></w:r>'.format
    gone = f'<w:del w:id="9" w:author="A">{mark(1)}</w:del>'
    _docx(path, f"<w:p>{_RUN('Total')}{gone}{mark(2)}</w:p>")
    with ZipFile(path) as source:
        parts = {name: source.read(name) for name in source.namelist()}
    held = "".join(
        f'<w:{kind} w:id="{n}">{_p(text)}</w:{kind}>' for n, text in ((1, "7849"), (2, note))
    )
    parts[f"word/{kind}s.xml"] = (
        f'<w:{kind}s {_NAMES}><w:{kind} w:id="0" w:type="separator">{_p("Notes to the total")}'
        f'</w:{kind}><w:{kind} w:id="-1" w:type="continuationSeparator">{_p("")}</w:{kind}>'
        f'{held}<w:{kind} w:id="3">{_p("7849")}</w:{kind}></w:{kind}s>'
    ).encode()
    links = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    link = f'<Relationship Id="n1" Type="{links}/{kind}s" Target="{kind}s.xml"/>'.encode()
    rels, end = "word/_rels/document.xml.rels", b"</Relationships>"
    parts[rels] = parts[rels].replace(end, link + end)
    with ZipFile(path, "w") as target:
        for name, data in parts.items():
            target.writestr(name, data)
    return path


def _with_running_text(path: Path, text: str, kind: str) -> Path:
    from docx import Document

    document = Document()
    document.add_paragraph("Total")
    getattr(document.sections[0], kind).paragraphs[0].text = text
    document.save(str(path))
    return path


@pytest.mark.parametrize("kind", ["footnote", "endnote", "header", "footer"])
def test_every_reader_finds_text_around_the_body(tmp_path: Path, kind: str) -> None:
    from coscribe.runtime_lg.request_check import _word
    from coscribe.tools._compare_documents import compare_files
    from coscribe.tools.office.pptx.engine import source_text

    make = _with_note if kind.endswith("note") else _with_running_text
    before = make(tmp_path / "a.docx", "See 7849", kind=kind)
    after = make(tmp_path / "b.docx", "See 8963", kind=kind)
    place = {"inside": f"{kind} 1, paragraph 1"}

    result = _search(tmp_path)(query="7849")
    assert result["matches"] == [{"path": "a.docx", **place, "text": "See 7849"}]
    assert source_text(before).split().count("7849") == 1
    assert "\n".join(_word(before)[1]).count("7849") == 1
    assert compare_files(before, after)["changes"] == [
        {"change": "changed", "where": place, "before": "See 7849", "after": "See 8963"}
    ]


@pytest.mark.parametrize("kind", ["footnote", "endnote"])
def test_words_typed_into_the_line_above_notes_are_found(tmp_path: Path, kind: str) -> None:
    _with_note(tmp_path / "a.docx", "See 7849", kind)
    (match,) = _search(tmp_path)(query="Notes to")["matches"]
    assert match["inside"] == f"{kind} separator, paragraph 1"


def test_what_a_word_file_brings_in_from_another_is_named(tmp_path: Path) -> None:
    from coscribe.tools._compare_documents import compare_files

    path = _docx(tmp_path / "a.docx", _p("Total 7849") + '<w:altChunk w:val="x"/>')
    result = _search(tmp_path)(query="7849")
    assert len(result["matches"]) == 1 and result["partly_searched"] == ["a.docx"]
    assert compare_files(path, path)["not_compared"] == ["an imported file"]


def test_list_markers_are_named_by_compare_but_make_no_search_partial(tmp_path: Path) -> None:
    from docx import Document
    from docx.oxml.ns import qn
    from lxml import etree

    from coscribe.tools._compare_documents import compare_files

    for name, style in (("plain.docx", "Heading 1"), ("list.docx", "List Number 2")):
        document = Document()
        document.add_paragraph("Total", style=style)
        document.save(str(tmp_path / name))
    plain, listed = tmp_path / "plain.docx", tmp_path / "list.docx"
    own = '<w:pPr><w:numPr><w:ilvl w:val="0"/><w:numId w:val="{}"/></w:numPr></w:pPr>'.format
    direct = _docx(tmp_path / "direct.docx", f"<w:p>{own(1)}{_RUN('Total')}</w:p>")
    off = _docx(tmp_path / "off.docx", f"<w:p>{own(0)}{_RUN('Total')}</w:p>")

    document = Document()
    document.add_paragraph("Total")
    properties = document.styles.element.find(f".//{qn('w:pPrDefault')}/{qn('w:pPr')}")
    etree.SubElement(etree.SubElement(properties, qn("w:numPr")), qn("w:numId")).set(
        qn("w:val"), "1"
    )
    document.save(str(tmp_path / "default.docx"))
    by_default = tmp_path / "default.docx"

    named = ["list numbers and bullets"]
    files = (plain, listed, direct, off, by_default)
    found = [compare_files(p, p).get("not_compared") for p in files]
    assert found == [None, named, named, None, named]
    assert "partly_searched" not in _search(tmp_path)(query="Total")


def test_a_symbol_is_read_as_its_place_in_its_font(tmp_path: Path) -> None:
    from coscribe.tools._compare_documents import compare_files

    symbol = '<w:p><w:r><w:t>Paid </w:t><w:sym w:font="Wingdings" w:char="{}"/></w:r></w:p>'.format
    before = _docx(tmp_path / "a.docx", symbol("F0A8"))
    after = _docx(tmp_path / "b.docx", symbol("F0FE"))
    (change,) = compare_files(before, after)["changes"]
    assert (change["before"], change["after"]) == ("Paid [Wingdings F0A8]", "Paid [Wingdings F0FE]")


def _drawn(uri: str) -> str:
    main = "http://schemas.openxmlformats.org/drawingml/2006/main"
    return f'<w:drawing><a:graphicData xmlns:a="{main}" uri="http://x/{uri}"/></w:drawing>'


_ART = '<w:pict><v:textpath xmlns:v="urn:schemas-microsoft-com:vml" string="7849"/></w:pict>'


@pytest.mark.parametrize(
    ("run", "named"),
    [
        (_ART, ["WordArt"]),
        (_drawn("chart"), ["a chart"]),
        (_drawn("diagram"), ["a SmartArt drawing"]),
        (_drawn("lockedCanvas"), ["a drawing"]),
        ("<w:object/>", ["an embedded object"]),
        ("<w:contentPart/>", ["a drawing by hand"]),
        ("<w:pict><w:control/></w:pict>", ["a form control"]),
        (
            '<w:fldChar w:fldCharType="begin"><w:ffData><w:ddList/></w:ffData></w:fldChar>',
            ["a form field"],
        ),
        ("<w:pgNum/><w:dayLong/>", ["a date", "a page number"]),
        ('<w:commentReference w:id="1"/>', ["comments"]),
        ("<w:ruby><w:rt/><w:rubyBase/></w:ruby>", ["the small text above a word"]),
        ("<w:new><w:t>7849</w:t></w:new>", ["an unknown element (new)"]),
        ('<x:new xmlns:x="urn:x"/>', ["an unknown element (new)"]),
        ("<w:tab/><w:br/><w:lastRenderedPageBreak/><w:footnoteRef/>", None),
        (_drawn("picture"), None),
        (_either(_drawn("wordprocessingShape"), _ART), None),
        (_either(_drawn("chart"), _drawn("picture")), ["a chart"]),
    ],
)
def test_what_shows_words_of_its_own_is_named(
    tmp_path: Path, run: str, named: list[str] | None
) -> None:
    from docx import Document

    from coscribe.runtime_lg.request_check import _word
    from coscribe.tools._compare_documents import compare_files
    from coscribe.tools.office.docx._structure import describe

    path = _docx(tmp_path / "a.docx", f"<w:p>{_RUN('Total')}<w:r>{run}</w:r></w:p>")
    assert _search(tmp_path)(query="Total").get("partly_searched") == (
        ["a.docx"] if named else None
    )
    assert compare_files(path, path).get("not_compared") == named
    line = f"not read: {', '.join(named or [])}"
    assert (f"[{line}]" in _word(path)[1]) == bool(named)
    assert describe(Document(str(path)), path.read_bytes()).startswith(line) == bool(named)


def test_the_search_names_the_way_to_an_inner_table_and_a_text_box(tmp_path: Path) -> None:
    body = _in_table(_p("one") + _in_table(_p("needle")) + _p("")) + _box(_p("x") + _p("needle"))
    _docx(tmp_path / "a.docx", body)
    assert _search(tmp_path)(query="needle")["matches"] == [
        {
            "path": "a.docx", "table": 1, "row": 1, "column": 1,
            "inside": "table 1, row 1, column 1", "text": "needle",
        },
        {"path": "a.docx", "paragraph": 1, "inside": "text box 1, paragraph 2", "text": "needle"},
    ]  # fmt: skip


def test_columns_are_counted_on_the_grid_of_the_table(tmp_path: Path) -> None:
    wide = '<w:gridSpan w:val="2"/>'
    skipped = '<w:tr><w:trPr><w:gridBefore w:val="2"/></w:trPr>' + _tc(_p("needle")) + "</w:tr>"
    _docx(tmp_path / "a.docx", _tbl(_tr(_tc(_p("Q1"), wide), _tc(_p("needle"))), skipped))
    found = _search(tmp_path)(query="needle")["matches"]
    assert [(m["row"], m["column"]) for m in found] == [(1, 3), (2, 3)]


@pytest.mark.parametrize("other", ["document", "macros"])
def test_a_word_file_with_macros_is_compared(tmp_path: Path, other: str) -> None:
    from coscribe.tools._compare_documents import compare_files

    before = _docx(tmp_path / "a.docm", _p("Pay 900 USD"), "macros")
    after = _docx(tmp_path / f"b.doc{'m' if other == 'macros' else 'x'}", _p("Pay 90 USD"), other)
    assert compare_files(before, before)["changes"] == []
    assert compare_files(before, after)["changes"] == [
        {
            "change": "changed", "where": {"paragraph": 1},
            "before": "Pay 900 USD", "after": "Pay 90 USD",
        }
    ]  # fmt: skip


@pytest.mark.parametrize(
    ("first", "second"),
    [(["A | B", "C"], ["A", "B | C"]), (["A\\", "B"], ["A", "\\B"]), (["", "A"], ["A", ""])],
)
def test_text_that_moves_to_another_cell_is_a_change(
    tmp_path: Path, first: list[str], second: list[str]
) -> None:
    from coscribe.tools._compare_documents import compare_files

    paths = [
        _docx(tmp_path / name, _tbl(_tr(*(_tc(_p(text)) for text in cells))))
        for name, cells in (("a.docx", first), ("b.docx", second))
    ]
    assert compare_files(*paths)["changed"] == 1
    assert compare_files(paths[0], paths[0])["changes"] == []


def test_a_page_break_is_no_text_and_a_line_break_is(tmp_path: Path) -> None:
    from docx import Document
    from docx.enum.text import WD_BREAK

    from coscribe.tools._office_search import _office_items

    document = Document()
    document.add_paragraph().add_run().add_break(WD_BREAK.PAGE)
    run = document.add_paragraph("over").add_run()
    run.add_break(WD_BREAK.COLUMN)
    run.add_break()
    run.add_text("due")
    document.save(str(tmp_path / "b.docx"))
    texts = _office_items(tmp_path / "b.docx")[0]  # type: ignore[index]
    assert [text for _, text in texts] == ["", "over\ndue"]

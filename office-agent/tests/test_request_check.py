"""The turn-end check that holds a request of many parts beside the files the turn wrote."""

from __future__ import annotations

from pathlib import Path
from typing import Any
from zipfile import ZipFile

import pytest
from docx import Document
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Inches
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command
from openpyxl import Workbook
from openpyxl.comments import Comment
from openpyxl.workbook.defined_name import DefinedName
from openpyxl.worksheet.datavalidation import DataValidation
from PIL import Image
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
from pypdf import PdfWriter
from pypdf.annotations import Text
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject, TextStringObject
from reportlab.pdfgen.canvas import Canvas

from coscribe.runtime import tool_metadata
from coscribe.runtime_lg import removal_check
from coscribe.runtime_lg.agent import build_langgraph_agent
from coscribe.runtime_lg.messages import is_plan_check, plan_check_message, steer_message
from coscribe.runtime_lg.removal_check import asks_for_removal
from coscribe.runtime_lg.request_check import has_many_parts, request_note, request_of

from .test_turn_checks import _call, _Model

_REQUEST = (
    "Publish the minutes: fill the attendance table, record the motions in order, change the "
    'status from "Draft" to "Final", keep the footer, and name the sheet `Decision Register`.'
)


@pytest.mark.parametrize(
    ("request_text", "many"),
    [
        (_REQUEST, True),
        ("- rename the title\n- delete slide 3\n- move the chart\n- fix totals\n- add notes", True),
        ("把标题改成年度总结，删除第三页，把图表移到最后，核对合计数字，并补充演讲备注。", True),
        ("Make a one-page summary of report.pdf in Word.", False),
        ("Fix the typo in the title, please.", False),
        ("把这份报告做成一页摘要。", False),
    ],
)
def test_only_a_request_of_many_parts_is_checked(request_text: str, many: bool) -> None:
    assert has_many_parts(request_text) is many


def _note(path: Path, request: str = _REQUEST, redact: Any = None) -> str | None:
    turn = [_call("c1", "Save", path=path.name)]
    messages = [HumanMessage(content=request), *turn]
    return request_note(messages, turn, {"Save"}, lambda name: path.parent / name, redact)


def test_a_word_file_is_shown_with_its_headings_tables_breaks_and_footer(tmp_path: Path) -> None:
    document = Document()
    document.add_heading("Minutes", 1)
    table = document.add_table(rows=1, cols=2)
    table.cell(0, 0).text, table.cell(0, 1).text = "Status", "Published"
    document.add_page_break()
    document.sections[0].footer.paragraphs[0].text = "Board copy"
    document.save(str(tmp_path / "m.docx"))
    note = _note(tmp_path / "m.docx") or ""
    assert "[Heading 1] Minutes" in note
    assert "Status | Published" in note
    assert "[page break]" in note
    assert "[footer] Board copy" in note
    assert _REQUEST in note
    assert "words in a picture: Draft; Final; Decision Register" in note


def test_a_long_workbook_is_shown_by_its_sheets_in_order(tmp_path: Path) -> None:
    book = Workbook()
    book.active.title = "Cover"
    register = book.create_sheet("Decision Register")
    register.append(["Motion", "Owner"])
    for row in range(400):
        register.append([f"motion {row}", "Final"])
    book.create_sheet("Lists").sheet_state = "hidden"
    book.save(tmp_path / "b.xlsx")
    note = _note(tmp_path / "b.xlsx") or ""
    assert 'shown="outline only"' in note
    assert note.index("[sheet] Cover") < note.index("[sheet] Decision Register (A1:B401)")
    assert "Lists (A1:A1, hidden)" in note
    assert "1: Motion | Owner" in note and "motion 399" not in note
    # The words of the part not shown still count as found.
    assert "in a picture: Draft\n" in note


def test_words_in_a_first_page_header_or_a_footer_table_are_found_and_shown(
    tmp_path: Path,
) -> None:
    document = Document()
    section = document.sections[0]
    section.different_first_page_header_footer = True
    section.first_page_header.paragraphs[0].add_run("Dr")
    section.first_page_header.paragraphs[0].add_run("aft")
    section.footer.add_table(1, 1, Inches(2)).cell(0, 0).text = "Final"
    document.core_properties.title = "Decision Register"
    document.save(str(tmp_path / "m.docx"))
    note = _note(tmp_path / "m.docx") or ""
    assert "[first page header] Draft" in note and "[footer] Final" in note
    assert "Quoted in the request and not found" not in note


def test_no_word_is_called_missing_from_a_pdf_with_a_page_without_text(tmp_path: Path) -> None:
    writer = PdfWriter()
    writer.add_blank_page(200, 200)
    writer.write(tmp_path / "p.pdf")
    note = _note(tmp_path / "p.pdf") or ""
    assert "[page 1]" in note and "Quoted in the request and not found" not in note


def test_a_filled_pdf_form_shows_its_values_and_has_no_word_called_missing(tmp_path: Path) -> None:
    page = Canvas(str(tmp_path / "f.pdf"))
    page.drawString(72, 720, "Status")
    page.acroForm.textfield(name="status", value="Final", x=130, y=712)
    page.save()
    note = _note(tmp_path / "f.pdf") or ""
    assert "[form field] status: Final" in note
    assert "Quoted in the request and not found" not in note


def test_words_are_not_called_missing_when_part_of_a_workbook_was_not_read(tmp_path: Path) -> None:
    book = Workbook()
    book.active["A20001"] = "Final"
    book.create_sheet("Decision Register").append(["Draft"])
    book.save(tmp_path / "b.xlsx")
    note = _note(tmp_path / "b.xlsx") or ""
    assert 'shown="outline only"' in note
    assert "[sheet] Decision Register" in note
    assert "Quoted in the request and not found" not in note


def test_a_deck_and_a_pdf_are_shown_by_their_slides_and_bookmarks(tmp_path: Path) -> None:
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[5])
    slide.shapes.title.text = "Final results"
    slide.notes_slide.notes_text_frame.text = "Say thanks"
    deck.save(str(tmp_path / "d.pptx"))
    writer = PdfWriter()
    writer.add_blank_page(200, 200)
    parent = writer.add_outline_item("Agenda", page_number=0)
    writer.add_outline_item("Attendance", page_number=0, parent=parent)
    writer.write(tmp_path / "p.pdf")

    of_deck = _note(tmp_path / "d.pptx") or ""
    of_pdf = _note(tmp_path / "p.pdf") or ""
    assert "[slide 1]\n## Final results" in of_deck and "[notes] Say thanks" in of_deck
    assert "[bookmark] Agenda (page 1)\n[bookmark]   Attendance (page 1)" in of_pdf


def test_a_stored_secret_in_a_file_is_blanked(tmp_path: Path) -> None:
    book = Workbook()
    book.active.append(["key", "sk-hidden"])
    book.save(tmp_path / "b.xlsx")

    note = _note(tmp_path / "b.xlsx", redact=lambda text: text.replace("sk-hidden", "[secret]"))
    assert note is not None and "sk-hidden" not in note and "[secret]" in note


def test_a_failed_reader_of_one_file_leaves_the_others(tmp_path: Path) -> None:
    (tmp_path / "broken.docx").write_text("no", encoding="utf-8")
    Workbook().save(tmp_path / "b.xlsx")
    turn = [_call("c1", "Save", path="b.xlsx"), _call("c2", "Save", path="broken.docx")]
    messages = [HumanMessage(content=_REQUEST), *turn]
    note = request_note(messages, turn, {"Save"}, lambda name: tmp_path / name, None) or ""
    assert "b.xlsx" in note and "broken.docx" not in note


@pytest.mark.parametrize(
    "arguments",
    [
        {"path": "old.docx", "save_as": "new.docx"},
        {"path": "new.docx", "template_path": "old.docx"},
        {"source": "old.docx", "destination": "new.docx"},
        {"path": "old.docx", "output_path": "new.docx", "to_format": "docx"},
        {"path": "new.doc", "to_format": "docx"},
    ],
)
def test_a_file_the_call_only_read_is_not_taken_for_its_output(
    tmp_path: Path, arguments: dict[str, str]
) -> None:
    for name, words in (("old", "Final"), ("new", "Draft Decision Register")):
        _word_saying(words, tmp_path / f"{name}.docx")
    turn = [_call("c1", "Save", **arguments)]
    messages = [HumanMessage(content=_REQUEST), *turn]
    note = request_note(messages, turn, {"Save"}, lambda name: tmp_path / name, None) or ""
    assert "old.docx" not in note
    assert "words in a picture: Final\n" in note


def test_nothing_is_sent_for_a_short_request_or_a_lost_or_broken_file(tmp_path: Path) -> None:
    (tmp_path / "broken.docx").write_text("no", encoding="utf-8")
    Workbook().save(tmp_path / "b.xlsx")

    assert _note(tmp_path / "broken.docx") is None
    assert _note(tmp_path / "gone.docx") is None
    assert _note(tmp_path / "b.xlsx", "Make a workbook.") is None


def test_the_request_is_what_the_user_said_before_and_during_the_turn() -> None:
    turn = [AIMessage("Working."), steer_message("and make it blue"), plan_check_message("Open")]
    said = "Change the title.\n\n(Attached files, now in the workspace: a.docx)"
    first = HumanMessage(content=said)
    messages = [HumanMessage(content="earlier"), AIMessage("ok"), first, *turn]

    assert request_of(messages, turn) == "Change the title.\n\nand make it blue"


def _agent_run(tmp_path: Path, request: str, replies: list[AIMessage]) -> tuple[_Model, Any]:
    def save(path: str, status: str) -> str:
        """Saves the minutes."""
        _word_saying(f"Status: {status}", tmp_path / path)
        return "saved"

    tool_metadata(save, category="documents", risk_category="WRITE_LOCAL")
    model = _Model(responses=replies, seen=[])
    agent = build_langgraph_agent(
        model,
        [save],
        "be helpful",
        checkpointer=InMemorySaver(),
        resolve_file=lambda name: tmp_path / name,
    )
    config: Any = {"configurable": {"thread_id": "t"}}
    result = agent.invoke({"messages": [HumanMessage(content=request)]}, config=config)
    while (tasks := agent.get_state(config).tasks) and tasks[0].interrupts:
        resume = {tasks[0].interrupts[0].id: {"decisions": [{"type": "approve"}]}}
        result = agent.invoke(Command(resume=resume), config)
    return model, result


def test_the_model_gets_the_saved_file_back_once_and_can_fix_what_it_missed(
    tmp_path: Path,
) -> None:
    model, result = _agent_run(
        tmp_path,
        _REQUEST,
        [
            _call("c1", "save", path="m.docx", status="Published"),
            AIMessage(content="Done."),
            _call("c2", "save", path="m.docx", status="Final"),
            AIMessage(content="The status is now Final."),
        ],
    )
    notes = [m for m in result["messages"] if is_plan_check(m)]
    assert len(notes) == 1
    assert "Status: Published" in notes[0].content
    assert model.i == 4
    assert result["messages"][-1].content == "The status is now Final."


def test_a_short_request_ends_when_the_model_stops(tmp_path: Path) -> None:
    model, result = _agent_run(
        tmp_path,
        "Write the minutes in Word.",
        [_call("c1", "save", path="m.docx", status="Draft"), AIMessage(content="Done.")],
    )
    assert model.i == 2
    assert not any(is_plan_check(m) for m in result["messages"])


_ALL = "Remove all client names."
_REMOVE = "Remove the client name `Hollis Bay` from this file before it goes out."


@pytest.mark.parametrize(
    ("request_text", "asks"),
    [
        (_REMOVE, True),
        ("Remove all SSNs and telephone numbers.", True),
        ("The copy must not contain contact details.", True),
        ("删除文件中的客户姓名和批注。", True),
        ("请把这份合同脱敏后发给我。", True),
        ("Delete slide 3.", False),
        ("Clean customer totals into one table.", False),
        ("Do not change the comments.", False),
        ("Do not remove the private name “Hollis Bay”.", False),
        ("Fix the title without removing or changing the comments.", False),
        ("Don't delete or strip the client names.", False),
        ("Do not remove the client name “Hollis Bay” or delete comments.", False),
        ("不要删除客户姓名。", False),
        ("不要删除客户姓名或清除批注。", False),
        ("Do not delete comments or notes; remove the client name.", True),
        ("Do not delete the notes, but remove the client names.", True),
        ("Remove the empty rows. Keep the notes.", False),
        ("Add a slide titled `Remove private data`.", False),
        ("删除第三页。", False),
    ],
)
def test_a_request_to_take_something_private_out_is_known(request_text: str, asks: bool) -> None:
    assert asks_for_removal(request_text) is asks


_MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"


def _repack(path: Path, **parts: str) -> None:
    with ZipFile(path) as package:
        held = {name: package.read(name) for name in package.namelist()}
    held |= {name.replace("__", "/"): text.encode() for name, text in parts.items()}
    with ZipFile(path, "w") as package:
        for name, data in held.items():
            package.writestr(name, data)


def _word_with(place: str, path: Path) -> None:
    document = Document()
    paragraph = document.add_paragraph("Terms for the buyer")
    run = paragraph.add_run(" Hollis Bay" if place in ("body", "hidden text", "split") else "")
    if place == "split":
        run.text = " Hollis"
        paragraph.add_run(" B").bold = True
        paragraph.add_run("ay")
    run.font.hidden = place == "hidden text" or None
    if place == "header":
        document.sections[0].header.paragraphs[0].text = "Hollis Bay"
    if place == "property":
        document.core_properties.keywords = "hollis  bay"
    if place == "comment":
        document.add_comment(run, text="Ask Hollis Bay", author="Rae")
    if place == "comment author":
        document.add_comment(run, text="Check", author="Hollis Bay")
    if place == "tracked deletion":
        paragraph._p.append(
            parse_xml(
                f'<w:del {nsdecls("w")} w:id="9" w:author="Rae"><w:r><w:delText>Hollis Bay'
                "</w:delText></w:r></w:del>"
            )
        )
    if place == "picture description":
        image = path.with_suffix(".png")
        Image.new("RGB", (4, 4)).save(image)
        document.add_picture(str(image))
        said = document.element.body.find(f".//{qn('wp:docPr')}")
        said.attrib.update({"title": "Rae Lund", "descr": "Hollis Bay pier"})
    document.save(str(path))
    if place == "custom data":
        _repack(path, **{"customXml__item9.xml": "<a><b>Hollis Bay</b></a>"})
    if place == "custom property":
        _repack(
            path,
            **{"docProps__custom.xml": '<Properties><property name="Client">Hollis Bay</property>'
               "</Properties>"},
        )  # fmt: skip


def _book_with(place: str, path: Path) -> None:
    book = Workbook()
    sheet = book.active
    sheet.append(["Item", "Total"])
    sheet.append(["Crates", 7])
    if place in ("body", "hidden row", "hidden column"):
        sheet["C3"] = "Hollis Bay"
    sheet.row_dimensions[3].hidden = place == "hidden row"
    sheet.column_dimensions["C"].hidden = place == "hidden column"
    if place in ("hidden sheet", "very hidden sheet"):
        other = book.create_sheet("Old")
        other["B7"] = "Hollis Bay"
        other.sheet_state = "hidden" if place == "hidden sheet" else "veryHidden"
    if place == "comment":
        sheet["A1"].comment = Comment("Hollis Bay asked", "Rae")
    if place == "defined name":
        book.defined_names["x"] = DefinedName("x", attr_text='"Hollis Bay"')
    if place == "property":
        book.properties.title = "Hollis Bay"
    if place == "header":
        sheet.oddHeader.center.text = "Hollis Bay"
    if place == "list choice":
        rule = DataValidation(type="list", formula1='"Hollis Bay,Other"', sqref="D1")
        sheet.add_data_validation(rule)
    book.save(path)


def _deck_with(place: str, path: Path) -> None:
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[5])
    slide.shapes.title.text = "Hollis Bay" if place in ("body", "hidden slide") else "Plan"
    if place == "hidden slide":
        slide._element.set("show", "0")
    if place == "notes":
        slide.notes_slide.notes_text_frame.text = "Thank Hollis Bay"
    if place == "layout":
        # Its title is a prompt, its footer is printed.
        for place in list(slide.slide_layout.placeholders)[:3]:
            place.text = "Hollis Bay" if "Footer" in place.name else "Type here"
    if place == "chart data":
        data = CategoryChartData()
        data.categories = ["Hollis Bay"]
        data.add_series("Sales", (3,))
        chart = slide.shapes.add_chart(XL_CHART_TYPE.PIE, 0, 0, 900000, 900000, data)
        # The chart's own copy is cleaned; the workbook behind it is not.
        for node in chart.chart.part._element.iter():
            if new := {"Hollis Bay": "Client A", "3": "8"}.get(node.text or ""):
                node.text = new
    deck.save(str(path))


_STREAMS = {
    "XML property": ("/Metadata", "", b'<x a="Hollis Bay"/>'),
    "script": ("/JS", "", b"Hollis Bay"),
    "XML form": ("/XFA", "", b"<x><a>Hol</a><b>lis Bay</b></x>"),
    "field drawing": ("/N", "/Subtype", rb"BT [(Hollis\040) -9 (Bay)] TJ ET"),
    "stamp": ("/N", "/Subtype", b"BT (Hollis Bay) Tj ET"),
    "damaged script": ("/JS", "/Filter", b"x"),
}


def _pdf_with(place: str, path: Path) -> None:
    page = Canvas(str(path), pagesize=(200, 200))
    page.drawString(20, 90, "Terms")
    page.save()
    writer = PdfWriter(clone_from=str(path))
    if place == "property":
        writer.add_metadata({"/Subject": "Hollis Bay"})
    if place == "note":
        writer.add_annotation(0, Text(rect=(1, 1, 9, 9), text="Call Hollis Bay"))
    if place in ("note author", "note subject"):
        note = Text(rect=(1, 1, 9, 9), text="Reviewed", title_bar="Rae")
        key = "/T" if place == "note author" else "/Subj"
        note[NameObject(key)] = TextStringObject("Hollis Bay")
        writer.add_annotation(0, note)
    if place == "empty field":
        writer.add_annotation(0, Text(rect=(1, 1, 9, 9), text=""))
        field = writer.pages[0]["/Annots"][0].get_object()
        field[NameObject("/Subtype")] = NameObject("/Widget")
        field[NameObject("/T")] = TextStringObject("Hollis Bay")
        names = map(NameObject, ("/1", "/2125551234", "/Rae Lund"))
        looks = DictionaryObject.fromkeys(names, DictionaryObject())
        field[NameObject("/AP")] = DictionaryObject({NameObject("/N"): looks})
    if place == "picture description":
        said = TextStringObject("Hollis Bay pier")
        tree = DictionaryObject({NameObject("/Alt"): said, NameObject("/Opt"): said})
        writer.root_object[NameObject("/StructTreeRoot")] = tree
    if place in _STREAMS:
        stream = DecodedStreamObject()
        key, kind, said = _STREAMS[place]
        stream.update({NameObject(kind): NameObject("/Form")} if kind else {})
        stream.set_data(said)
        look = DictionaryObject({NameObject(key): writer._add_object(stream)})
        writer.root_object.update({NameObject("/AP"): look} if place == "stamp" else look)
    if place == "attached file":
        writer.add_attachment("Hollis Bay.txt", b"Rae Lund")
    writer.write(path)


def _word_saying(text: str, path: Path) -> None:
    document = Document()
    document.add_paragraph(text)
    document.save(str(path))


_MAKERS = {".docx": _word_with, ".xlsx": _book_with, ".pptx": _deck_with, ".pdf": _pdf_with}


@pytest.mark.parametrize(
    ("suffix", "place"),
    [
        *((".docx", place) for place in (
            "body", "split", "header", "hidden text", "property", "custom property", "comment",
            "comment author", "tracked deletion", "picture description", "custom data",
        )),
        *((".xlsx", place) for place in (
            "body", "hidden row", "hidden column", "hidden sheet", "very hidden sheet", "comment",
            "defined name", "property", "header", "list choice",
        )),
        *((".pptx", place) for place in ("body", "hidden slide", "notes", "layout", "chart data")),
        *((".pdf", place) for place in (
            "property", "XML property", "note", "note author", "note subject",
            "picture description", "attached file", "empty field", "script",
            "XML form", "field drawing",
        )),
    ],
)  # fmt: skip
def test_a_word_is_found_wherever_it_stays(tmp_path: Path, suffix: str, place: str) -> None:
    path = tmp_path / f"out{suffix}"
    _MAKERS[suffix](place, path)
    assert f'"Hollis Bay" in out{suffix}: ' in (_note(path, _REMOVE) or "")

    assert place != "layout" or "slideLayout6.xml] Hollis Bay" in str(_note(path, "Redact it."))
    assert place != "chart data" or "sheet1.xml] 3\n" in f"{_note(path, _ALL)}\n"
    _MAKERS[suffix]("nowhere", path)
    assert "that the request quotes" not in (_note(path, _REMOVE) or "")


@pytest.mark.parametrize("place", ["attached file", "XML property"])
def test_a_word_found_out_of_sight_is_not_called_absent(tmp_path: Path, place: str) -> None:
    _pdf_with(place, tmp_path / "out.pdf")
    note = _note(tmp_path / "out.pdf", "Remove the names “Hollis Bay” and “Rae Lund”.") or ""
    lines = note.splitlines()
    absent = next((line for line in lines if "attached file that was not read" in line), "")
    assert "Rae Lund" in absent and "Hollis Bay" not in absent
    assert '- "Hollis Bay" in out.pdf' in note


def test_what_a_reader_does_not_see_is_listed_without_a_word_to_look_for(tmp_path: Path) -> None:
    _word_with("comment", path := tmp_path / "out.docx")
    note = _note(path, "Take out all personal notes, please.") or ""
    assert "[comment by Rae] Ask Hollis Bay" in note and "must not say what was taken" in note
    assert "that the request quotes" not in note
    assert _note(path, "Fix the typo in the title, please.") is None


def test_a_quoted_word_is_looked_for_as_a_whole_word(tmp_path: Path) -> None:
    path = tmp_path / "out.docx"
    _word_saying("Hollis Bay, Client A, Rate 7, drafting", path)
    request = "Delete the private names “Hollis Bay” and `Draft`, but keep `Client A`."
    note = _note(path, f"{request}\nSet the title to `Rate 7`.")
    assert note is not None and '"Draft" in' not in note
    for held in ("Hollis Bay", "Client A", "Rate 7"):
        assert f'- "{held}" in out.docx' in note


@pytest.mark.parametrize(
    "request_text",
    [
        "Remove the private names other than `Client A`, such as `Hollis Bay`.",
        "The private name `Hollis Bay` must be removed. Preserve `Client A`.",
        "Don't delete the client `Client A`, only take out 'Hollis Bay'.",
        "Remove the client's name, which is “Hollis Bay”, from “Client A”.",
        "请将客户姓名“Hollis Bay”删除，《Client A》不动。",
    ],
)
def test_no_quoted_word_is_said_to_have_to_go(tmp_path: Path, request_text: str) -> None:
    """The sentence says it, in more ways than the check could read."""
    _word_saying("Hollis Bay, Client A", tmp_path / "out.docx")
    note = _note(tmp_path / "out.docx", request_text) or ""
    assert "A word it wants kept or added" in note
    assert '- "Hollis Bay" in out.docx' in note and '- "Client A" in out.docx' in note


def test_a_file_too_large_to_scan_is_named(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(removal_check, "_PACKAGE_BYTES", 10)
    _word_with("body", tmp_path / "out.docx")
    assert "out.docx could not be scanned" in (_note(tmp_path / "out.docx", _REMOVE) or "")


def test_a_long_list_of_hidden_places_is_cut_with_its_count(tmp_path: Path) -> None:
    document = Document()
    for number in range(60):
        run = document.add_paragraph("x").add_run()
        document.add_comment(run, text=f"note {number}", author="Rae")
    document.save(str(tmp_path / "out.docx"))
    note = _note(tmp_path / "out.docx", "Delete all comments and notes.") or ""
    assert "note 30" in note and "note 59" not in note and " more" in note.splitlines()[-1]


@pytest.mark.parametrize(
    ("request_text", "said"),
    [
        ("Remove phone numbers, home addresses, and claimant names.", "Home address: done"),
        ("Remove all legal-strategy notes from the report.", "One legal strategy note withheld"),
        ("删除所有客户联系方式和内部备注说明。", "客户联系方式已移除"),
        ("请将客户联系方式删除。", "客户联系方式已移除"),
        ("Home addresses must be removed.", "Home address: done"),
    ],
)
def test_a_file_that_tells_what_went_is_shown(tmp_path: Path, request_text: str, said: str) -> None:
    for text, shown in ((said, True), ("Private details were checked", False)):
        _word_saying(text, tmp_path / "out.docx")
        note = _note(tmp_path / "out.docx", request_text) or ""
        assert ("name a kind of detail" in note) is shown
        assert not shown or text in note


def test_a_cleaned_kind_of_markup_may_be_named(tmp_path: Path) -> None:
    _word_saying("Word comments and private metadata: cleaned", tmp_path / "out.docx")
    note = _note(tmp_path / "out.docx", "Remove Word comments and private metadata.") or ""
    assert "name a kind of detail" not in note


def test_each_sheet_that_holds_the_word_is_named(tmp_path: Path) -> None:
    book = Workbook()
    for title in ("Raw", "Release"):
        sheet = book.create_sheet(title)
        for row in range(5):
            sheet.append([row, "Internal Note", "Hollis Bay"])
    book.save(tmp_path / "out.xlsx")
    note = _note(tmp_path / "out.xlsx", 'Remove any internal "Hollis Bay" notes.') or ""
    (still, named) = (line for line in note.splitlines() if 'in out.xlsx: Raw: "' in line)
    assert still.startswith('- "Hollis Bay"') and named.startswith('- "internal notes"')
    assert '; Release: "' in still and '; Release: "' in named


def test_a_sheet_that_keeps_the_word_hides_no_other_place(tmp_path: Path) -> None:
    book = Workbook()
    book.active.title = "Raw"
    book.active["A1"] = "Hollis Bay"
    book.save(tmp_path / "kept.xlsx")
    kept = 'kept.xlsx: Raw: "1: Hollis Bay"; stored in xl/worksheets/sheet1.xml (1)'
    assert f'- "Hollis Bay" in {kept}' in str(_note(tmp_path / "kept.xlsx", _REMOVE)).splitlines()

    release = book.create_sheet("Release")
    rule = DataValidation(type="list", formula1='"Hollis Bay"', sqref="D1", prompt="Ask Rae")
    release.add_data_validation(rule)
    book.defined_names["x"] = DefinedName("x", attr_text='"Rae Lund"', comment="Our lead")
    for name, said in (("y", "Release!$A$1,'My B'!$B:$B"), ("z", "2125551234")):
        book.defined_names[name] = DefinedName(name, attr_text=said)
    book.save(tmp_path / "out.xlsx")
    note = _note(tmp_path / "out.xlsx", _REMOVE) or ""
    assert 'Raw: "1: Hollis Bay"; ' in note and 'sheet2.xml: ""Hollis Bay""' in note
    listed = str(_note(tmp_path / "out.xlsx", _ALL))
    assert '[choices or message of a cell] Ask Rae | "Hollis Bay"' in str(listed)
    assert str(listed).count('[text kept under a name] Our lead | "Rae Lund"') == 1
    assert "under a name] 2125551234" in listed and "Release!" not in listed


@pytest.mark.parametrize(
    "cell",
    [
        '<c r="A1" t="str"><f>"Hollis "&amp;"Bay"</f><v>Hollis Bay</v></c>'
        '<c r="A2"><f>A3</f><v>2125551234</v></c>',
        '<c r="A1"/></row></sheetData><dataValidations><dataValidation type="list" sqref="B1" '
        'prompt="_x0048_ollis Bay"/></dataValidations><sheetData><row>',
    ],
    ids=["stored result", "coded character"],
)
def test_a_kept_word_hides_no_stored_result_and_no_coded_text(tmp_path: Path, cell: str) -> None:
    path = tmp_path / "out.xlsx"
    book = Workbook()
    book.active["A1"] = "Hollis Bay"
    book.create_sheet("Release")
    book.save(path)
    sheet = f'<worksheet xmlns="{_MAIN}"><sheetData><row r="1">{cell}</row></sheetData></worksheet>'
    _repack(path, **{"xl__worksheets__sheet2.xml": sheet})
    note = _note(path, _REMOVE) or ""
    assert "xl/worksheets/sheet1 to 2.xml (1 each)" in note
    assert ("formulas in xl/worksheets/sheet2.xml] Hollis Bay | 212" in note) == ("<f>" in cell)


def test_a_stored_text_that_no_cell_shows_is_named(tmp_path: Path) -> None:
    path = tmp_path / "out.xlsx"
    book = Workbook()
    book.active["B1"] = "Hollis Bay"
    book.save(path)
    with ZipFile(path) as package:
        sheet = package.read("xl/worksheets/sheet1.xml").decode()
        links = package.read("xl/_rels/workbook.xml.rels").decode()
        types = package.read("[Content_Types].xml").decode()
    kind = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/sharedStrings"
    link = f'<Relationship Id="rId99" Type="{kind}" Target="sharedStrings.xml"/></Relationships>'
    cell, above = '<c r="A1" t="s"><v>0</v></c>', '<rPh sb="0" eb="6"><t>Rae</t></rPh>'
    kind = "application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"
    part = f'<Override PartName="/xl/sharedStrings.xml" ContentType="{kind}"/></Types>'
    _repack(
        path,
        **{
            "xl__sharedStrings.xml": f'<sst xmlns="{_MAIN}"><si><t>Crates</t>{above}</si>'
            '<si><t>Hollis Bay</t><rPh sb="0" eb="10"><t>ホリス</t></rPh></si></sst>',
            "xl__worksheets__sheet1.xml": sheet.replace("<c ", cell + "<c "),
            "xl___rels__workbook.xml.rels": links.replace("</Relationships>", link),
            "[Content_Types].xml": types.replace("</Types>", part),
        },
    )
    note = _note(path, _REMOVE) or ""
    assert 'Sheet: "1: Crates | Hollis Bay"' in note
    assert "[text that no cell shows any more] Hollis Bay" in note
    assert "shows any more] Crates" not in note and "above characters] Rae | ホリス" in note


def test_a_kept_word_hides_no_unread_part(tmp_path: Path) -> None:
    """The reader leaves out a note that nothing refers to, and the name of an empty field."""
    _word_with("body", path := tmp_path / "out.docx")
    main = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    said = "<w:p><w:r><w:t>Hollis Bay</w:t></w:r></w:p>"
    _repack(
        path,
        **{
            "word__footnotes.xml": f'<w:footnotes xmlns:w="{main}"><w:footnote w:id="7">{said}'
            "</w:footnote></w:footnotes>"
        },
    )
    stored = "word/document.xml (1), word/footnotes.xml (1)"
    assert f"stored in {stored}" in (_note(path, _REMOVE) or "")

    _word_with("picture description", path)
    assert "description] Rae Lund | Hollis Bay pier" in str(_note(path, "Remove client names."))
    said = f'<w:hdr xmlns:w="{main}"><docPr descr="Hollis Bay pier"/></w:hdr>'
    parts = {f"word__header{n}.xml": said for n in range(7, 40)}
    # A name can stand beside child elements, before, after or across them.
    beside = "Hollis Bay<flag/>|<flag/>Hollis Bay|<b>Hollis</b> Bay|Hol<b>lis Bay</b>"
    beside += "|Hollis Bay<b>next</b>|<a>Hol</a><b>lis Bay</b>"
    for n, text in enumerate(beside.split("|"), 1):
        parts[f"customXml__item{n}.xml"] = f"<record>{text}</record>"
    parts["customXml__item9.xml"] = "<r><a>Hollis Bay<b/></a><c>Hollis Bay</c></r>"
    _repack(path, **parts)
    note = _note(path, _REMOVE) or ""
    stored = "customXml/item1 to 6.xml (1 each), word/header7 to 39.xml (1 each)"
    assert f"word/document.xml (1), {stored}, customXml/item9.xml (2)" in note

    _pdf_with("property", path := tmp_path / "out.pdf")
    assert "; stored in PDF /Subject (1)" in (_note(path, _REMOVE) or "")
    _pdf_with("empty field", path)
    kept = str(removal_check.left_behind(_REMOVE, [("out.pdf", path, ["[page 1]", "Hollis Bay"])]))
    assert 'page 1: "Hollis Bay"' in kept and "stored in PDF /T (1)" in kept
    assert "[text under PDF /T] Hollis Bay" in kept and "check box] Rae Lund | 2125551234\n" in kept
    _pdf_with("picture description", path)
    listed = str(_note(path, _ALL))
    assert "[picture description] H" in listed and "[choice of a form field] H" in listed
    for place, said in (("damaged script", "decoded] PDF /JS"), ("stamp", "stamp draws] H")):
        _pdf_with(place, path)
        assert said in str(_note(path, _ALL))


@pytest.mark.parametrize(
    ("name", "broken"),
    [("Hollis Bay", ["Call Hollis", "Bay now"]), ("霍利斯湾", ["Call 霍利", "斯湾"])],
)
def test_a_name_broken_over_lines_is_found(tmp_path: Path, name: str, broken: list[str]) -> None:
    text = ["[page 1]", f"{name} asked", "[page 2]", *broken]
    _pdf_with("nowhere", path := tmp_path / "out.pdf")
    note = removal_check.left_behind(f"Remove the client “{name}”.", [("out.pdf", path, text)])
    assert note is not None and f'page 1: "{name} asked"; page 2: "Call ' in note


def test_a_paragraph_that_keeps_the_word_hides_no_attribute(tmp_path: Path) -> None:
    _word_with("split", path := tmp_path / "out.docx")
    assert "stored in word/document.xml (1)" in (_note(path, _REMOVE) or "")
    document = Document(str(path))
    document.element.body.append(
        parse_xml(
            f'<w:sdt {nsdecls("w")}><w:sdtPr><w:tag w:val="Q"/><w:dropDownList><w:listItem '
            'w:value="1" w:displayText="Hollis Bay"/></w:dropDownList></w:sdtPr>'
            '<w:instrText>LINK "C:\\Ra</w:instrText><w:instrText>e"</w:instrText>'
            '<w:rPrChange w:author="Rae Lund"/><w:bookmarkStart w:name="Hollis_Bay"/></w:sdt>'
        )
    )
    document.save(str(path))
    assert 'word/document.xml: "Hollis Bay"' in (_note(path, _REMOVE) or "")
    note = str(_note(path, _ALL))
    assert "[choices of a form field] Hollis Bay | 1" in note and "[tag] Q" in note
    assert "protected ranges] Hollis_Bay" in note and '[field code] LINK "C:\\Rae"' in note
    assert "[name kept with the tracked changes] Rae Lund" in note


@pytest.mark.parametrize("name", ["李", "Q", "12 Long Harbour Road, " * 8 + "Leith"])
def test_a_quoted_name_of_any_length_is_looked_for(tmp_path: Path, name: str) -> None:
    _word_saying(f"Call {name} now, {list(range(100, 145))}", path := tmp_path / "out.docx")
    names = "".join(f"“{number}”" for number in range(100, 145))
    note = str(_note(path, f"Remove the private names “{name}”{names}. Keep the “-” and “–”."))
    assert all(f'"{said}" in out.docx' in note for said in (name, 144))
    assert '"-" in' not in note and '"–" in' not in note


def test_marks_that_nobody_sees_do_not_hide_a_name(tmp_path: Path) -> None:
    path = tmp_path / "out.docx"
    _word_saying("O’Hara\u2011Bay, O'Ha\u00adra Bay, O'Hara\u00a0Bay, O'\u200bHara Bay", path)
    assert "document.xml (4)" in (_note(path, "Remove the client name “O'Hara Bay”.") or "")

    _word_saying("Call Hollis%20Bay", path)
    assert "that the request quotes" not in (_note(path, _REMOVE) or "")


def test_codes_around_a_name_do_not_hide_it(tmp_path: Path) -> None:
    path = tmp_path / "out.xlsx"
    book = Workbook()
    book.active["A1"] = "A&B Bay"
    book.create_sheet().oddHeader.center.text = "A&&B Bay"
    book.create_sheet().oddHeader.center.text = "&K01+049A&&B Bay&P"
    book.create_sheet()["A1"].hyperlink = "https://example.com/A&B%20Bay_2.xlsx"
    book.save(path)
    kind = "http://schemas.openxmlformats.org/officeDocument/2006"
    vector = "<v:vector><v:variant><v:lpstr>A&amp;B Bay</v:lpstr></v:variant></v:vector>"
    said = f'<Properties xmlns="{kind}/custom-properties" xmlns:v="{kind}/docPropsVTypes">'
    said += f'<property name="Clients">{vector}</property></Properties>'
    box = f'<wsDr xmlns:a="{kind}"><a:p><a:r><a:t>Rae </a:t></a:r><a:r><a:t>Lund</a:t></a:r></a:p>'
    box += "<a:p>1.5</a:p></wsDr>"
    saved = "<a><n v='7'/><s v='Li'/><n v='2125551234'/><scenario name='x'><inputCells val='Q'/>"
    saved += (
        "</scenario><z formatCode='&quot;Rae Lund&quot;0&quot;212 555 1234&quot;'/><y>Our lead</y>"
    )
    saved += "<filter val='Ann'/><person displayName='c' userId='r@x.org'/><connection name='c'>"
    saved += "<dbPr connection='PWD=1' command='SELECT 2'/></connection></a>"
    _repack(path, **{"docProps__custom.xml": said, "xl__draw.xml": box, "xl__pivot.xml": saved})
    note = str(_note(path, "Remove the client name “A&B Bay”."))
    told = "] x | Q;] c | PWD=1 | SELECT 2;filter] Ann;c | r@x.org;draw.xml] Rae Lund\n;"
    told += "pivot.xml] Rae Lund | 212 555 1234 | Our lead | Li | 2125551234;[link] https://example.com/A&B%20Bay_2.xlsx"
    assert all(said in note for said in told.split(";"))
    stored = "xl/worksheets/_rels/sheet4.xml.rels (1), docProps/custom.xml (1)"
    assert "sheets/sheet1 to 4.xml (1 each)" in note and stored in note, note
    assert "in xl/worksheets/sheet4.xml (1), " in str(_note(path, "Delete client “A&B%20Bay”"))


def test_a_hidden_sheet_with_a_large_empty_area_is_scanned_fast(tmp_path: Path) -> None:
    book = Workbook()
    sheet = book.create_sheet("100%25")
    sheet["A1"], sheet["XFD1048576"].number_format = "Hollis Bay", "0.00"
    sheet.sheet_state = "hidden"
    book.save(tmp_path / "out.xlsx")
    assert "[hidden sheet] 100%25: Hollis Bay" in str(_note(tmp_path / "out.xlsx", _REMOVE))

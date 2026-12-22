"""The turn-end check that holds a request of many parts beside the files the turn wrote."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from docx import Document
from docx.shared import Inches
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command
from openpyxl import Workbook
from pptx import Presentation
from pypdf import PdfWriter
from reportlab.pdfgen import canvas

from coscribe.runtime import tool_metadata
from coscribe.runtime_lg.agent import build_langgraph_agent
from coscribe.runtime_lg.messages import is_plan_check, plan_check_message, steer_message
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
    page = canvas.Canvas(str(tmp_path / "f.pdf"))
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
        document = Document()
        document.add_paragraph(words)
        document.save(str(tmp_path / f"{name}.docx"))
    turn = [_call("c1", "Save", **arguments)]
    messages = [HumanMessage(content=_REQUEST), *turn]

    note = request_note(messages, turn, {"Save"}, lambda name: tmp_path / name, None) or ""

    assert "old.docx" not in note
    assert "words in a picture: Final\n" in note


def test_nothing_is_sent_for_a_short_request_or_a_file_that_is_gone_or_broken(
    tmp_path: Path,
) -> None:
    (tmp_path / "broken.docx").write_text("no", encoding="utf-8")
    Workbook().save(tmp_path / "b.xlsx")

    assert _note(tmp_path / "broken.docx") is None
    assert _note(tmp_path / "gone.docx") is None
    assert _note(tmp_path / "b.xlsx", "Make a workbook.") is None


def test_the_request_is_what_the_user_said_before_and_during_the_turn() -> None:
    turn = [
        AIMessage("Working."),
        steer_message("and make it blue"),
        plan_check_message("Open tasks"),
    ]
    first = HumanMessage(
        content="Change the title.\n\n(Attached files, now in the workspace: a.docx)"
    )
    messages = [HumanMessage(content="earlier"), AIMessage("ok"), first, *turn]

    assert request_of(messages, turn) == "Change the title.\n\nand make it blue"


def _agent_run(tmp_path: Path, request: str, replies: list[AIMessage]) -> tuple[_Model, Any]:
    def save(path: str, status: str) -> str:
        """Saves the minutes."""
        document = Document()
        document.add_paragraph(f"Status: {status}")
        document.save(str(tmp_path / path))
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

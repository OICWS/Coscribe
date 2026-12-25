"""When the lists of changes that the writes returned make the closing check needless."""

import json
import zipfile
from pathlib import Path
from typing import Any

import pytest
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from langchain_core.messages import HumanMessage, ToolMessage
from openpyxl import Workbook
from openpyxl.comments import Comment

from coscribe.runtime_lg import request_check
from coscribe.runtime_lg.listed_changes import exact_values, holds_value, replaced
from coscribe.runtime_lg.request_check import request_note
from coscribe.tools._what_changed import what_changed

from .test_turn_checks import _call

_REQUEST = (
    "Finish the record: set the number to TRAIN-042, change the status from `Draft` to `Final`, "
    "write the total in the last line, keep the title, and keep the closing line."
)
_AMOUNT_TOO = _REQUEST.replace("the total in", "the total 1,140 in")


def _letter(path: Path, *lines: str) -> bytes:
    document = Document()
    for line in lines:
        document.add_paragraph(line)
    document.save(str(path))
    return path.read_bytes()


def _note(
    folder: Path,
    value: dict[str, Any],
    name: str = "RunPython",
    request: str = _REQUEST,
    **args: Any,
) -> str | None:
    turn = [_call("c1", name, **args), ToolMessage(json.dumps(value), tool_call_id="c1")]
    messages = [HumanMessage(content=request), *turn]
    return request_note(messages, turn, {"Save"}, lambda n: folder / n, None)


@pytest.fixture
def edited(tmp_path: Path) -> dict[str, Any]:
    before = _letter(tmp_path / "r.docx", "Record", "No. ?", "Draft", "Total ?", "End")
    after = _letter(tmp_path / "r.docx", "Record", "No. TRAIN-042", "Final", "Total 1140", "End")
    return {"file": "r.docx", **what_changed("word", before, after)}


def test_whole_lists_that_agree_with_the_request_need_no_closing_check(
    tmp_path: Path, edited: dict[str, Any]
) -> None:
    script = {"files_written": ["r.docx"], "what_changed": [edited]}
    assert _note(tmp_path, script) is None
    assert _note(tmp_path, {"what_changed": [edited]}, "Save", path="r.docx") is None


@pytest.mark.parametrize(
    "less",
    [
        {"not_compared": ["the whole file"]},
        {"changes_not_listed": 3},
        {"changes": "none", "other_changes": []},
    ],
)
def test_a_list_that_is_cut_or_empty_does_not_settle_it(
    tmp_path: Path, edited: dict[str, Any], less: dict[str, Any]
) -> None:
    assert _note(tmp_path, {"files_written": ["r.docx"], "what_changed": [{**edited, **less}]})


def test_a_file_without_a_list_does_not_settle_it(tmp_path: Path, edited: dict[str, Any]) -> None:
    assert _note(tmp_path, {"files_written": ["r.docx"]})
    _letter(tmp_path / "new.docx", "TRAIN-042", "Final", "Draft", "1,140")
    assert _note(tmp_path, {"files_written": ["r.docx", "new.docx"], "what_changed": [edited]})


@pytest.mark.parametrize("missed", ["TRAIN-042", "Final", "1140"])
def test_a_word_or_value_of_the_request_that_is_missing_is_named(
    tmp_path: Path, missed: str
) -> None:
    before = _letter(tmp_path / "r.docx", "No. ?", "Draft", "Total ?")
    lines = [line.replace(missed, "?") for line in ("No. TRAIN-042", "Final", "Total 1140")]
    after = _letter(tmp_path / "r.docx", *lines)
    entry = {"file": "r.docx", **what_changed("word", before, after)}
    listed = {"files_written": ["r.docx"], "what_changed": [entry]}
    note = _note(tmp_path, listed, request=_AMOUNT_TOO) or ""
    named = note.rsplit("words in a picture: ", 1)[1]
    assert ("1,140" if missed == "1140" else missed) in named


def test_codes_and_amounts_are_values_and_counts_and_file_names_are_not() -> None:
    request = (
        "1. 填 TRAIN-042，金额 $1,140，比例 0.64，缺测值 -9999。\n"
        "2. Take 12 rows from report-2024.xlsx, cell B5, on 2 slides."
    )
    assert exact_values(request) == ["TRAIN-042", "1,140", "0.64", "-9999"]


def _script(path: Path, before: list[str], after: list[str]) -> dict[str, Any]:
    pair = _letter(path, *before), _letter(path, *after)
    entry = {"file": path.name, **what_changed("word", *pair)}
    return {"files_written": [path.name], "what_changed": [entry]}


def test_a_quoted_text_that_is_only_gone_is_looked_at(tmp_path: Path) -> None:
    request = (
        "Finish the record: set the date to May 2, change the status from `Draft` to `Final`, "
        "write the total in the last line, keep the title, and keep `Signed by the board`."
    )
    before = ["Record", "Draft", "Signed by the board", "?"]
    kept = _script(tmp_path / "r.docx", before, ["Record", "Final", before[2], "May 2"])
    assert _note(tmp_path, kept, request=request) is None
    lost = _script(tmp_path / "r.docx", before, ["Record", "Final", "", "May 2"])
    assert "Signed by the board" in (_note(tmp_path, lost, request=request) or "")


def test_two_values_that_can_stand_in_each_others_place_are_looked_at(
    tmp_path: Path, edited: dict[str, Any]
) -> None:
    said = {"files_written": ["r.docx"], "what_changed": [edited]}
    assert _note(tmp_path, said) is None
    assert _note(tmp_path, said, request=_AMOUNT_TOO)


@pytest.mark.parametrize(
    ("words", "pairs"),
    [
        ("change the total from 1,140 to 2,000", {"1,140": "2,000"}),
        ("replace 1,140 with 2,000", {"1,140": "2,000"}),
        ("合计 1,140 改为 2,000", {"1,140": "2,000"}),
        ("increase the total from 1,140 by 2,000", {}),
        ("add 1,140 to 2,000", {}),
        ("do not change the total from 1,140 to 2,000", {}),
        ("Don't, for any reason, change 1,140 to 2,000", {}),
        ("不要把合计 1,140 改为 2,000", {}),
        ("Change the total from 1,140 to 2,000 only with approval", {}),
        ("Change 1,140 to 2,000 after the board has met", {}),
        ("Change 1,140 to 2,000. Do this only if the total has been approved.", {}),
        ("将合计 1,140 改为 2,000 仅在获得批准后执行", {}),
        ("将合计 1,140 改为 2,000。如果未获批，保持原样", {}),
        ("Change 1,140 to 2,000 without touching the format", {"1,140": "2,000"}),
        ("将合计 1,140 改为 2,000，不要动格式", {"1,140": "2,000"}),
        ("Do not touch the title. Change 1,140 to 2,000", {"1,140": "2,000"}),
        ("change the title, then add 1,140 to 2,000", {}),
    ],
)
def test_only_a_replacement_the_request_asks_for_counts(words: str, pairs: dict[str, str]) -> None:
    assert replaced(words, exact_values(words)) == pairs


def test_a_replacement_a_later_write_undid_is_looked_at(tmp_path: Path) -> None:
    lines = ["No. TRAIN-042", "Draft", "?"]
    first = _script(tmp_path / "r.docx", lines, [lines[0], "Final", "12"])
    then = _script(tmp_path / "r.docx", [lines[0], "Final", "12"], [lines[0], "Rejected", "12"])
    said = {**first, "what_changed": [*first["what_changed"], *then["what_changed"]]}
    assert _note(tmp_path, said)


def test_a_text_replaced_only_once_is_looked_at(tmp_path: Path) -> None:
    before = ["No. TRAIN-042", "Draft", "Draft", "?"]
    said = _script(tmp_path / "r.docx", before, [before[0], "Final", "Draft", "12"])
    assert _note(tmp_path, said)


@pytest.mark.parametrize("kept_in", ["a cell past the reading limit", "a comment"])
def test_a_text_left_where_the_reader_does_not_show_it_is_looked_at(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kept_in: str
) -> None:
    monkeypatch.setattr(request_check, "_MAX_CELLS", 2)
    path = tmp_path / "b.xlsx"

    def book(status: str, left: bool) -> bytes:
        workbook = Workbook()
        sheet = workbook.active
        sheet["A1"], sheet["A2"] = status, "TRAIN-042"
        if left and kept_in == "a comment":
            sheet["A2"].comment = Comment("Draft", "Ann")
        elif left:
            for row in range(3, 9):
                sheet.cell(row, 1, "Draft")
        workbook.save(path)
        return path.read_bytes()

    for left in (False, True):
        entry = {"file": "b.xlsx", **what_changed("book", book("Draft", left), book("Final", left))}
        note = _note(tmp_path, {"files_written": ["b.xlsx"], "what_changed": [entry]})
        assert (note is not None) is left


def test_a_replacement_made_the_wrong_way_round_is_looked_at(tmp_path: Path) -> None:
    before = ["Record", "No. TRAIN-042", "Final", "Total 1140"]
    said = _script(tmp_path / "r.docx", before, [*before[:2], "Draft", before[3]])
    assert "Final" in (_note(tmp_path, said) or "").rsplit("words in a picture: ", 1)[1]


def test_a_style_or_a_longer_word_is_no_sign_that_a_text_was_written(tmp_path: Path) -> None:
    request = (
        "Finish the record: add a heading `Title`, change the status from `Draft` to `Final`, "
        "write the total in the last line, keep the date, and keep the closing line."
    )
    before = ["Record", "Draft", "?"]
    right = _script(tmp_path / "r.docx", before, ["Record", "Final", "12", "Title"])
    assert _note(tmp_path, right, request=request) is None
    for lines in (["Record", "Final", "12"], ["Record", "Final", "12", "Subtitle"]):
        wrong = _script(tmp_path / "r.docx", before, lines)
        assert _note(tmp_path, wrong, request=request)


def test_a_longer_amount_that_went_is_not_the_one_asked_for(tmp_path: Path) -> None:
    request = (
        "Finish the budget: set the total to 1,140, set the reserve to 2,000, keep the title, "
        "keep the notes under the table, and keep the closing line."
    )
    said = _script(tmp_path / "r.docx", ["Total ?", "11,140"], ["Total ?", "2,000"])
    assert _note(tmp_path, said, request=request)


def test_two_values_named_one_after_the_other_are_no_replacement(tmp_path: Path) -> None:
    request = (
        "Finish the budget: keep the total at 1,140 and set the reserve to 2,000, keep the title, "
        "keep the notes under the table, and keep the closing line."
    )
    said = _script(tmp_path / "r.docx", ["Total 1,140", "?"], ["Total 2,000", "?"])
    assert _note(tmp_path, said, request=request)
    asked = request.replace("keep the total at 1,140 and set the reserve to", "change 1,140 to")
    assert _note(tmp_path, said, request=asked) is None


@pytest.mark.parametrize("last", ["Approved", "Rejected"])
def test_a_text_only_the_workbooks_store_still_has_is_missing(tmp_path: Path, last: str) -> None:
    book = Workbook()
    book.active.append(["Status", last])
    book.active.append(["Total", 5])
    book.save(tmp_path / "b.xlsx")
    with zipfile.ZipFile(tmp_path / "b.xlsx", "a") as package:
        package.writestr("xl/sharedStrings.xml", "<sst><si><t>Approved</t></si></sst>")
    request = (
        "Finish the sheet: keep `Approved` as the status, set the total, keep the header, "
        "keep the formats, and keep the column widths."
    )
    change = {"where": {"cell": "B2"}, "before": "", "after": "5"}
    listed = {
        "files_written": ["b.xlsx"],
        "what_changed": [{"file": "b.xlsx", "changes": [change]}],
    }
    assert (_note(tmp_path, listed, request=request) is None) is (last == "Approved")


def test_a_tracked_deletion_is_not_the_text_it_took_out(tmp_path: Path) -> None:
    request = (
        "Finish the record: keep `Signed by the board`, set the date, write the total in the last "
        "line, keep the title, and keep the closing line."
    )
    before = ["Record", "Signed by the board", "?"]
    said = _script(tmp_path / "r.docx", before, [*before[:2], "May 2"])
    assert _note(tmp_path, said, request=request) is None
    document = Document(str(tmp_path / "r.docx"))
    run = document.paragraphs[1].runs[0]._r
    run[0].tag = qn("w:delText")
    deletion = OxmlElement("w:del")
    run.addprevious(deletion)
    deletion.append(run)
    document.save(str(tmp_path / "r.docx"))
    assert _note(tmp_path, said, request=request)


def test_a_text_replaced_in_one_place_and_kept_in_another_is_looked_at(tmp_path: Path) -> None:
    request = (
        "Finish the record: change the heading from `Draft` to `Final`, but keep Draft in the "
        "appendix, set the date, keep the title, and keep the closing line."
    )
    said = _script(tmp_path / "r.docx", ["Draft", "Appendix", "Draft"], ["Final", "Appendix", "-"])
    assert _note(tmp_path, said, request=request)


def test_an_amount_inside_a_formula_is_not_the_amount_shown(tmp_path: Path) -> None:
    request = (
        "Finish the sheet: set the total to 1,140, keep the header, keep the notes, keep the "
        "formats, and keep the column widths."
    )
    for total in ("=1140*2", 1140):
        book = Workbook()
        book.active.append(["Total", total, "note"])
        book.save(tmp_path / "b.xlsx")
        change = {"where": {"cell": "B1"}, "before": "", "after": str(total)}
        entry = {"file": "b.xlsx", "changes": [change]}
        said = {"files_written": ["b.xlsx"], "what_changed": [entry]}
        assert (_note(tmp_path, said, request=request) is None) is (total == 1140)


def test_a_request_to_take_names_out_is_always_looked_at(tmp_path: Path) -> None:
    request = (
        "Before I share this: remove all personal information, change the status to `Final`, "
        "keep the title, and keep the closing line."
    )
    said = _script(tmp_path / "r.docx", ["Ann Lee", "Draft", "End"], ["Ann Lee", "Final", "End"])
    assert "Ann Lee" in (_note(tmp_path, said, request=request) or "")


@pytest.mark.parametrize(
    ("held", "value", "holds"),
    [
        ("total 21,140", "1,140", False),
        ("total 1140.00 eur", "1,140", True),
        ("total 1,140.50", "1,140", False),
        ("11401", "1,140", False),
        ("0.640", "0.64", True),
        ("0.645", "0.64", False),
        ("no. train-042.", "TRAIN-042", True),
        ("train-0421", "TRAIN-042", False),
        ("missing: 9999", "-9999", False),
        ("missing: \u22129999", "-9999", True),
        ("total -1140", "1,140", False),
        ("2019-1140", "1,140", True),
    ],
)
def test_a_longer_number_does_not_stand_for_the_one_asked_for(
    held: str, value: str, holds: bool
) -> None:
    assert holds_value(held, value) is holds

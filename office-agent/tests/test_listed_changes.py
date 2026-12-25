"""When the lists of changes that the writes returned make the closing check needless."""

import json
from pathlib import Path
from typing import Any

import pytest
from docx import Document
from langchain_core.messages import HumanMessage, ToolMessage

from coscribe.runtime_lg.listed_changes import exact_values
from coscribe.runtime_lg.request_check import request_note
from coscribe.tools._what_changed import what_changed

from .test_turn_checks import _call

_REQUEST = (
    "Finish the record: set the number to TRAIN-042, change the status from `Draft` to `Final`, "
    "write the total 1,140 in the last line, keep the title, and keep the closing line."
)


def _letter(path: Path, *lines: str) -> bytes:
    document = Document()
    for line in lines:
        document.add_paragraph(line)
    document.save(str(path))
    return path.read_bytes()


def _note(folder: Path, value: dict[str, Any], name: str = "RunPython", **args: Any) -> str | None:
    turn = [_call("c1", name, **args), ToolMessage(json.dumps(value), tool_call_id="c1")]
    messages = [HumanMessage(content=_REQUEST), *turn]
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
    note = _note(tmp_path, {"files_written": ["r.docx"], "what_changed": [entry]}) or ""
    named = note.rsplit("words in a picture: ", 1)[1]
    assert ("1,140" if missed == "1140" else missed) in named


def test_codes_and_amounts_are_values_and_counts_and_file_names_are_not() -> None:
    request = (
        "1. 填 TRAIN-042，金额 $1,140，比例 0.64，缺测值 -9999。\n"
        "2. Take 12 rows from report-2024.xlsx, cell B5, on 2 slides."
    )
    assert exact_values(request) == ["TRAIN-042", "1,140", "0.64", "9999"]

"""The codes and amounts of a request, and the closing check that names a missing one."""

from pathlib import Path

import pytest
from docx import Document
from langchain_core.messages import HumanMessage

from coscribe.runtime_lg.named_values import exact_values, holds_value
from coscribe.runtime_lg.request_check import _without_renderings, request_note

from .test_turn_checks import _call

_REQUEST = (
    "Finish the record: set the number to TRAIN-042, change the status from `Draft` to `Final`, "
    "write the total 1,140 in the last line, keep the title, and keep the closing line."
)


def _note(folder: Path, *lines: str) -> str:
    document = Document()
    for line in lines:
        document.add_paragraph(line)
    document.save(str(folder / "r.docx"))
    turn = [_call("c1", "Save", path="r.docx")]
    messages = [HumanMessage(content=_REQUEST), *turn]
    return request_note(messages, turn, {"Save"}, lambda n: folder / n, None) or ""


@pytest.mark.parametrize("missed", ["TRAIN-042", "Final", "1140"])
def test_a_word_or_value_of_the_request_that_is_missing_is_named(
    tmp_path: Path, missed: str
) -> None:
    lines = [line.replace(missed, "?") for line in ("No. TRAIN-042", "Final", "Total 1140")]
    named = _note(tmp_path, *lines).rsplit("words in a picture: ", 1)[1]
    assert ("1,140" if missed == "1140" else missed) in named


def test_a_file_with_every_word_and_value_has_none_called_missing(tmp_path: Path) -> None:
    note = _note(tmp_path, "No. TRAIN-042", "Draft, now Final", "Total 1140")
    assert "No. TRAIN-042" in note and "words in a picture: " not in note


@pytest.mark.parametrize("asked", [False, True])
def test_a_pdf_that_nobody_asked_for_is_not_read_beside_an_office_file(asked: bool) -> None:
    names = ["r.docx", "r.pdf"]
    request = "Finish the record" + (" and export a PDF" if asked else "")
    assert _without_renderings(names, request) == (names if asked else ["r.docx"])
    assert _without_renderings(["r.pdf"], request) == ["r.pdf"]


def test_codes_and_amounts_are_values_and_counts_and_file_names_are_not() -> None:
    request = (
        "1. 填 TRAIN-042，金额 $1,140，比例 0.64，缺测值 -9999。\n"
        "2. Take 12 rows from report-2024.xlsx, cell B5, on 2 slides."
    )
    assert exact_values(request) == ["TRAIN-042", "1,140", "0.64", "-9999"]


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

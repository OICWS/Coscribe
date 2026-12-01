"""The checkboxes op's `list`: what is ticked, listed beside the table and closing up."""

from __future__ import annotations

from pathlib import Path

import pytest
from openpyxl import Workbook, load_workbook

from coscribe.tools.office.xlsx.build import modify_workbook, write_cells


def _tags(path: Path) -> Path:
    book = Workbook()
    sheet = book.active
    sheet.title = "Tags"
    sheet.append(["Kind", "Tag one", "Tag two"])
    sheet.append(["Basic", "New user", "Online"])
    sheet.append([None, "Old user", None])
    sheet.append(["Hobby", "Travel", "Games"])
    sheet.merge_cells("A2:A3")
    book.save(path)
    return path


def test_the_list_names_each_ticked_item_with_its_group_and_closes_up(tmp_path: Path) -> None:
    path = _tags(tmp_path / "tags.xlsx")

    modify_workbook(
        path,
        [
            {
                "op": "checkboxes",
                "sheet": "Tags",
                "range": "B2:C4",
                "link": "P2",
                "list": "I2",
                "list_with": "A",
            }
        ],
    )
    # Boxes by rows: B2, C2, B3, B4, C4 -> links P2:P6. Tick C2, B3 and C4.
    report = write_cells(
        path,
        [{"sheet": "Tags", "at": "P3", "rows": [[True], [True], [False], [True]]}],
        overwrite=True,
    )

    assert report["recalc"]["total_errors"] == 0
    values = load_workbook(path, data_only=True)["Tags"]
    listed = [(values[f"I{r}"].value, values[f"J{r}"].value) for r in range(2, 7)]
    assert listed[:3] == [("Basic", "Online"), ("Basic", "Old user"), ("Hobby", "Games")]
    assert all(not group and not item for group, item in listed[3:])
    formulas = load_workbook(path)["Tags"]
    assert formulas["J2"].value.startswith("=IFERROR(INDEX($B$2:$C$4,")  # the labels themselves
    assert formulas["I2"].value.startswith("=IFERROR(INDEX($A$2:$A$4,")
    # Beside each link: its running count, row and column in B2:C4, and its group's row (A2:A3
    # is one merged group).
    assert [formulas[f"{c}4"].value for c in "QRST"] == [
        '=IF(P4,COUNTIF(P$2:P4,TRUE),"")',
        2,
        1,
        1,
    ]
    assert "{" not in formulas["J2"].value  # no array formula


def test_without_a_group_the_list_holds_the_items_alone(tmp_path: Path) -> None:
    path = _tags(tmp_path / "tags.xlsx")

    modify_workbook(
        path,
        [{"op": "checkboxes", "sheet": "Tags", "range": "B2:C4", "link": "P2", "list": "I2"}],
    )

    sheet = load_workbook(path)["Tags"]
    nth = "MATCH(ROWS($I$2:I2),$Q$2:$Q$6,0)"
    assert sheet["I2"].value == (
        f'=IFERROR(INDEX($B$2:$C$4,INDEX($R$2:$R$6,{nth}),INDEX($S$2:$S$6,{nth})),"")'
    )
    assert sheet["J2"].value is None and sheet["T2"].value is None


def test_a_list_never_writes_over_cells_that_hold_something(tmp_path: Path) -> None:
    path = _tags(tmp_path / "tags.xlsx")
    book = load_workbook(path)
    book["Tags"]["I4"] = "keep"
    book.save(path)

    with pytest.raises(ValueError, match="the list would write over I4"):
        modify_workbook(
            path,
            [{"op": "checkboxes", "sheet": "Tags", "range": "B2:C4", "link": "P2", "list": "I2"}],
        )
    assert load_workbook(path)["Tags"]["I4"].value == "keep"


def test_the_list_and_its_workings_never_overlap_and_the_workings_are_hidden(
    tmp_path: Path,
) -> None:
    path = _tags(tmp_path / "tags.xlsx")
    op = {"op": "checkboxes", "sheet": "Tags", "range": "B2:C4", "link": "H2", "list": "I2"}

    with pytest.raises(ValueError, match="put the link cells right of the list"):
        modify_workbook(path, [op])

    modify_workbook(path, [{**op, "link": "K2"}])
    sheet = load_workbook(path)["Tags"]
    assert all(sheet.column_dimensions[c].hidden for c in "KLMN")
    assert not sheet.column_dimensions["I"].hidden

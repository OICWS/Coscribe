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
    assert all(group in (None, "") and item in (None, "") for group, item in listed[3:])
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
        f'=IFERROR(INDEX($B$2:$C$4,INDEX($R$2:$R$6,{nth}),INDEX($S$2:$S$6,{nth}))&"","")'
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


def _ticked(path: Path, op: dict[str, str], ticks: dict[str, bool]) -> list[tuple[object, object]]:
    modify_workbook(path, [{"op": "checkboxes", "sheet": "Tags", **op}])
    book = load_workbook(path)
    for cell, ticked in ticks.items():
        book["Tags"][cell] = ticked
    book.save(path)
    write_cells(path, [{"sheet": "Tags", "at": "Z1", "rows": [["x"]]}], overwrite=True)
    values = load_workbook(path, data_only=True)["Tags"]
    return [(values[f"I{r}"].value, values[f"J{r}"].value) for r in range(2, 4)]


def test_a_blank_group_cell_reads_the_label_above_it_and_nothing_shows_zero(
    tmp_path: Path,
) -> None:
    path = tmp_path / "tags.xlsx"
    book = Workbook()
    sheet = book.active
    sheet.title = "Tags"
    for row in (["Kind", "Tag one"], ["Basic", "New user"], [None, "Old user"], [None, None]):
        sheet.append(row)
    book.save(path)

    listed = _ticked(path, {"range": "B2:B4", "link": "P2", "list": "I2", "list_with": "A"},
                     {"P3": True})  # fmt: skip

    assert listed[0] == ("Basic", "Old user")
    assert all(value in (None, "") for value in listed[1])  # never 0


def test_a_group_merged_from_above_the_boxes_still_names_its_label(tmp_path: Path) -> None:
    path = _tags(tmp_path / "tags.xlsx")

    listed = _ticked(path, {"range": "B3:C4", "link": "P2", "list": "I2", "list_with": "A"},
                     {"P2": True})  # fmt: skip

    assert listed[0] == ("Basic", "Old user")
    assert load_workbook(path)["Tags"]["I2"].value.startswith("=IFERROR(INDEX($A$2:$A$4,")


def test_running_the_same_list_again_writes_over_its_own_workings(tmp_path: Path) -> None:
    path = _tags(tmp_path / "tags.xlsx")
    op = {"op": "checkboxes", "sheet": "Tags", "range": "B2:C4", "link": "P2", "list": "I2"}

    modify_workbook(path, [op])
    modify_workbook(path, [op])

    assert load_workbook(path)["Tags"]["I2"].value.startswith("=IFERROR(INDEX($B$2:$C$4,")


def test_a_column_inside_a_wider_col_range_is_left_shown(tmp_path: Path) -> None:
    path = _tags(tmp_path / "tags.xlsx")
    book = load_workbook(path)
    book["Tags"].column_dimensions.group("I", "T", hidden=False)
    book["Tags"].column_dimensions["I"].width = 14
    book.save(path)

    modify_workbook(
        path,
        [{"op": "checkboxes", "sheet": "Tags", "range": "B2:C4", "link": "P2", "list": "I2"}],
    )

    spans = [(d.min, d.max) for d in load_workbook(path)["Tags"].column_dimensions.values()]
    assert (9, 20) in spans
    assert not any(lo <= 16 <= hi and (lo, hi) != (9, 20) for lo, hi in spans)

"""Results that Excel works out by a workbook's own settings: filters, precision, arrays."""

import re
from datetime import datetime
from pathlib import Path
from typing import Any
from zipfile import ZipFile

import pytest
from coscribe_xlsx import open_workbook, snapshot
from openpyxl import Workbook, load_workbook
from openpyxl.worksheet.filters import AutoFilter
from openpyxl.worksheet.formula import ArrayFormula
from openpyxl.worksheet.table import Table

from coscribe.tools.office.xlsx import workbook_findings
from coscribe.tools.office.xlsx.build import modify_workbook, recalculate_workbook, write_cells
from coscribe.tools.office.xlsx.calc_limits import _shown_exactly
from coscribe.tools.office.xlsx.precedents import Precedents


def _book(rows: list[list[Any]], **cells: Any) -> Workbook:
    book = Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.title = "S"
    for row in rows:
        sheet.append(row)
    for address, value in cells.items():
        sheet[address] = value
    return book


def _saved(book: Workbook, path: Path) -> Path:
    book.save(path)
    return path


def _write(path: Path, at: str, *rows: list[Any]) -> dict[str, Any]:
    return write_cells(path, [{"sheet": "S", "at": at, "rows": list(rows)}], overwrite=True)


def _shown(path: Path, *cells: str) -> list[Any]:
    sheet = load_workbook(path, data_only=True)["S"]
    return [sheet[cell].value for cell in cells]


def _replace(path: Path, part: str, old: bytes, new: bytes) -> None:
    with ZipFile(path) as archive:
        entries = {name: archive.read(name) for name in archive.namelist()}
    assert old in entries[part]
    entries[part] = entries[part].replace(old, new)
    with ZipFile(path, "w") as archive:
        for name, data in entries.items():
            archive.writestr(name, data)


# --- array formulas (bug 344) ---------------------------------------------------------------


def _array(path: Path, ref: str = "C1:C3", **cells: Any) -> Path:
    first = ref.partition(":")[0]
    formula = {first: ArrayFormula(ref, "=B1:B3*2"), "D1": "=SUM(C1:C3)", "D2": "=C3"}
    return _saved(_book([["a", 10], ["b", 20], ["c", 30]], **formula, **cells), path)


def test_every_result_of_an_array_formula_is_written(tmp_path: Path) -> None:
    path = _array(tmp_path / "a.xlsx")

    report = _write(path, "B3", [90])

    assert _shown(path, "C1", "C2", "C3", "D1", "D2") == [20, 40, 180, 240, 180]
    assert report["recalc"]["total_formulas"] == 3
    assert "recalculated S!C3" in report["receipt"]["allowed_consequences"]
    assert report["receipt"]["collateral"] == []

    _write(path, "B2", [50])
    assert _shown(path, "C2", "C3", "D1") == [100, 180, 300]


def test_recalculating_corrects_a_stale_result_of_an_array_formula(tmp_path: Path) -> None:
    path = _array(tmp_path / "a.xlsx", C2=40, C3=60)
    _replace(path, "xl/worksheets/sheet1.xml", b"<v>30</v>", b"<v>90</v>")

    recalculate_workbook(path)

    assert _shown(path, "C2", "C3", "D2") == [40, 180, 180]


def test_part_of_an_array_formula_is_not_written_over(tmp_path: Path) -> None:
    path = _array(tmp_path / "a.xlsx")
    original = path.read_bytes()

    with pytest.raises(ValueError, match="S!C1:C3 is filled by one array formula"):
        _write(path, "C3", [7])
    assert path.read_bytes() == original

    _write(path, "C1", [1], [2], [3])
    assert _shown(path, "C1", "C2", "C3", "D1") == [1, 2, 3, 6]


def test_an_array_formula_with_more_cells_than_results_is_named(tmp_path: Path) -> None:
    path = _array(tmp_path / "a.xlsx", ref="E1:E4", F1="=SUM(E1:E4)")

    with pytest.raises(ValueError, match=r"unverified at S!E1, S!F1\."):
        _write(path, "B3", [90])


@pytest.mark.parametrize(("value", "fits"), [(9, True), (0, False)])
def test_a_dynamic_array_is_only_written_where_it_keeps_its_size(
    tmp_path: Path, value: int, fits: bool
) -> None:
    path = tmp_path / "d.xlsx"
    spilled = ArrayFormula("C1:C2", "=_xlfn._xlws.FILTER(A1:A3,A1:A3>1)")
    _saved(_book([[1], [2], [3]], C1=spilled, C2=3, E1="=SUM(C1:C2)"), path)
    _replace(path, "xl/worksheets/sheet1.xml", b'<c r="C1"', b'<c r="C1" cm="1"')

    if not fits:
        with pytest.raises(ValueError, match="unverified at S!C1, S!E1"):
            _write(path, "A3", [value])
        with pytest.raises(ValueError, match="unverified at S!C1, S!E1"):
            _write(path, "A1", [5])  # One result more than the range has room for.
        return
    copy = Path(_write(path, "A3", [value])["path"])
    assert _shown(copy, "C1", "C2", "E1") == [2, 9, 11]


def test_a_cell_of_its_own_beside_a_dynamic_array_is_not_one_of_its_results(
    tmp_path: Path,
) -> None:
    path = tmp_path / "d.xlsx"
    spilled = ArrayFormula("C1:C2", "=_xlfn._xlws.FILTER(A1:A3,A1:A3>1)")
    _saved(_book([[1], [2], [3]], C1=spilled, C2=3, C3="end", D1="=SUM(C1:C2)"), path)
    _replace(path, "xl/worksheets/sheet1.xml", b'<c r="C1"', b'<c r="C1" cm="1"')
    before = path.read_bytes()

    copy = Path(_write(path, "A3", [9])["path"])
    assert _shown(copy, "C1", "C2", "C3", "D1") == [2, 9, "end", 11]

    path.write_bytes(before)
    with pytest.raises(ValueError, match="unverified at S!C1, S!D1"):
        _write(path, "A1", [5])  # A third result has no room.


# --- filters (bug 338) ----------------------------------------------------------------------


def _filtered(path: Path, *, hidden: tuple[int, ...] = (3,), active: bool = True) -> Path:
    rows = [["State", "N"], ["READY", 10], ["HOLD", 100], ["READY", 20], ["", ""], ["x", 5]]
    book = _book(rows, D1="=SUBTOTAL(9,B2:B4)", D2="=SUBTOTAL(109,B2:B4)", D3="=SUM(B2:B4)")
    sheet = book["S"]
    sheet["D4"], sheet["D5"] = "=SUBTOTAL(9,B2:B6)", "=IF(D3>0,SUBTOTAL( 3 ,B2:B4),0)"
    sheet.auto_filter.ref = "A1:B4"
    if active:
        sheet.auto_filter.add_filter_column(0, ["READY"])
    for row in hidden:
        sheet.row_dimensions[row].hidden = True
    return _saved(book, path)


def test_a_subtotal_leaves_out_the_rows_a_filter_hides(tmp_path: Path) -> None:
    path = _filtered(tmp_path / "f.xlsx")

    _write(path, "B2", [40])

    assert _shown(path, "D1", "D2", "D3", "D4", "D5") == [60, 60, 160, 65, 2]
    assert load_workbook(path)["S"]["D1"].value == "=SUBTOTAL(9,B2:B4)"

    modify_workbook(path, [{"op": "rows", "sheet": "S", "rows": "8:8", "height": 30}])
    assert _shown(path, "D1", "D2", "D3") == [60, 60, 160]


def test_a_subtotal_counts_rows_hidden_by_hand(tmp_path: Path) -> None:
    path = _filtered(tmp_path / "f.xlsx", active=False)

    _write(path, "B2", [40])

    assert _shown(path, "D1", "D2", "D3") == [160, 60, 160]


def test_a_subtotal_over_both_kinds_of_hidden_rows_is_named(tmp_path: Path) -> None:
    path = _filtered(tmp_path / "f.xlsx", hidden=(3, 6))

    with pytest.raises(ValueError, match=r"unverified at S!D4\."):
        _write(path, "B2", [40])


def _with_results(path: Path, **results: float) -> Path:
    """The workbook with these results saved for its formulas, as another program left them."""
    part = "xl/worksheets/sheet1.xml"
    for address, value in results.items():
        with ZipFile(path) as archive:
            text = archive.read(part).decode()
        cell = re.search(rf'<c r="{address}"[^>]*><f>.*?</f><v\s*/?>(?:</v>)?', text)
        assert cell is not None
        new = re.sub(r"<v\s*/?>(?:</v>)?$", f"<v>{value}</v>", cell[0])
        _replace(path, part, cell[0].encode(), new.encode())
    return path


@pytest.mark.parametrize(
    ("states", "hidden", "saved"),
    [
        # Rows 3 and 5 are filtered out, row 4 was hidden by hand.
        (["OPEN", "CLOSED", "OPEN", "CLOSED", "OPEN"], (3, 4, 5), 90),
        # The filter hides nothing.
        (["OPEN"] * 5, (4,), 150),
    ],
)
def test_a_saved_total_that_counts_a_hidden_row_is_not_replaced(
    tmp_path: Path, states: list[str], hidden: tuple[int, ...], saved: int
) -> None:
    rows = [["State", "N"], *([state, 10 * n] for n, state in enumerate(states, 1))]
    book = _book(rows, D1="=SUBTOTAL(9,B2:B6)", D2="=SUBTOTAL(109,B2:B6)", E1="=D1*2", F1=1)
    sheet = book["S"]
    sheet["G1"] = "=F1+1"
    sheet.auto_filter.ref = "A1:B6"
    sheet.auto_filter.add_filter_column(0, ["OPEN"])
    for row in hidden:
        sheet.row_dimensions[row].hidden = True
    path = _with_results(_saved(book, tmp_path / "h.xlsx"), D1=saved, E1=2 * saved, G1=2)

    with pytest.raises(ValueError, match=r"unverified at S!D1, S!E1\."):
        _write(path, "B2", [47])

    _write(path, "F1", [5])
    assert _shown(path, "D1", "E1", "G1") == [saved, 2 * saved, 6]
    modify_workbook(path, [{"op": "rows", "sheet": "S", "rows": "9:9", "height": 30}])
    assert _shown(path, "D1", "E1", "G1") == [saved, 2 * saved, 6]


def test_a_small_hidden_row_shows_in_a_large_saved_total(tmp_path: Path) -> None:
    path = _filtered(tmp_path / "f.xlsx")
    book = load_workbook(path)
    book["S"]["B2"] = 10**12
    _with_results(_saved(book, path), D1=10**12 + 120)

    with pytest.raises(ValueError, match="unverified at S!D1"):
        _write(path, "B2", [40])


def test_an_outdated_total_says_nothing_about_hidden_rows(tmp_path: Path) -> None:
    path = _filtered(tmp_path / "f.xlsx")
    book = load_workbook(path)
    book["S"]["B4"] = "=F1*2"
    book["S"]["F1"] = 10
    _with_results(_saved(book, path), B4=18, D1=28)

    _write(path, "B2", [40])

    assert _shown(path, "D1", "D2", "D3") == [58, 58, 158]


def test_a_filtered_row_stays_out_when_its_value_changes_to_match(tmp_path: Path) -> None:
    path = _filtered(tmp_path / "f.xlsx")

    _write(path, "A3", ["READY"])

    assert _shown(path, "D1", "D2", "D3") == [30, 30, 130]


def test_a_subtotal_that_leaves_out_every_hidden_row_is_never_in_doubt(tmp_path: Path) -> None:
    path = _filtered(tmp_path / "f.xlsx", hidden=(3, 6))
    book = load_workbook(path)
    book["S"]["D4"] = "=SUBTOTAL(109,B2:B6)"
    _saved(book, path)

    _write(path, "B2", [40])

    assert _shown(path, "D4") == [60]


def test_a_filter_in_a_table_and_a_repeated_formula(tmp_path: Path) -> None:
    book = _book([["State", "N", "M"], ["READY", 10, 1], ["HOLD", 100, 2], ["READY", 20, 3]])
    sheet = book["S"]
    table = Table(displayName="Stock", ref="A1:C4")
    table.autoFilter = AutoFilter(ref="A1:C4")
    table.autoFilter.add_filter_column(0, ["READY"])
    sheet.add_table(table)
    sheet.row_dimensions[3].hidden = True
    sheet["E1"], sheet["F1"] = "=SUBTOTAL(9,B2:B4)", "=SUBTOTAL(9,C2:C4)"
    sheet["G1"] = "=SUBTOTAL(1,Stock[N])"
    path = _saved(book, tmp_path / "t.xlsx")
    part = "xl/worksheets/sheet1.xml"
    _replace(
        path, part, b"<f>SUBTOTAL(9,B2:B4)", b'<f t="shared" si="0" ref="E1:F1">SUBTOTAL(9,B2:B4)'
    )
    _replace(path, part, b"<f>SUBTOTAL(9,C2:C4)</f>", b'<f t="shared" si="0"/>')

    _write(path, "B2", [40])

    assert _shown(path, "E1", "F1", "G1") == [60, 4, 30]


# --- precision as displayed (bug 330) -------------------------------------------------------


def _as_displayed(path: Path, number_format: str) -> Path:
    book = _book([[3, "=A1/3", "=B1*3"]])
    for cell in "ABC":
        book["S"][f"{cell}1"].number_format = number_format
    book.calculation.fullPrecision = False
    return _saved(book, path)


def test_a_result_that_excel_would_round_is_named(tmp_path: Path) -> None:
    path = _as_displayed(tmp_path / "p.xlsx", "0.00")

    _write(path, "A1", [6])
    assert _shown(path, "B1", "C1") == [2, 6]

    before = path.read_bytes()
    with pytest.raises(ValueError, match="unverified at S!B1, S!C1.*precision as displayed"):
        _write(path, "A1", [2])
    assert path.read_bytes() == before


@pytest.mark.parametrize("held", [True, False])
def test_every_result_of_an_array_formula_is_checked_for_rounding(
    tmp_path: Path, held: bool
) -> None:
    book = _book([[None, 3], [None, 3]], C1=ArrayFormula("C1:C2", "=B1:B2/3"), D1="=C2*3")
    if held:
        book["S"]["C2"] = 1
        book["S"]["C2"].number_format = "0.00"
    book.calculation.fullPrecision = False
    path = _saved(book, tmp_path / "p.xlsx")

    _write(path, "B2", [6])
    assert _shown(path, "C1", "C2", "D1") == [1, 2, 6]

    if held:
        with pytest.raises(ValueError, match="unverified at S!C1, S!D1"):
            _write(path, "B2", [2])
    else:  # The file has no look for the cell, so it shows the whole number.
        _write(path, "B2", [2])
        assert _shown(path, "D1") == [2]


def test_a_time_behind_a_shown_date_is_not_exact(tmp_path: Path) -> None:
    book = _book([[datetime(2026, 1, 2), "=A1-INT(A1)", 1, "=C1+1"]])
    book["S"]["A1"].number_format = "yyyy-mm-dd"
    book.calculation.fullPrecision = False
    path = _saved(book, tmp_path / "p.xlsx")

    _write(path, "C1", [2])
    assert _shown(path, "B1", "D1") == [0, 3]

    book["S"]["A1"].value = datetime(2026, 1, 2, 12)
    book["S"]["A1"].number_format = "yyyy-mm-dd"
    _saved(book, path)
    with pytest.raises(ValueError, match=r"unverified at S!B1\."):
        _write(path, "C1", [2])


def test_a_general_number_is_not_rounded_as_displayed(tmp_path: Path) -> None:
    path = _as_displayed(tmp_path / "p.xlsx", "General")

    _write(path, "A1", [2])

    assert _shown(path, "C1") == [2]


@pytest.mark.parametrize(
    ("value", "number_format", "exact"),
    [
        (2.01, "0.00", True),
        (0.1 + 0.2, "0.0", True),
        (2 / 3, "0.00", False),
        (0.125, "0.0%", True),
        (0.1255, "0.0%", False),
        (1500, "#,##0,", False),
        (2000, '#,##0,"k"', True),
        (-1.5, "0.0_);(0)", False),
        (0.5, '"about ;"0.0', True),
        (46374, "yyyy-mm-dd", True),
        (46374.5, "yyyy-mm-dd", False),
        (123, "0.0E+00", False),
        (1.5, "0.0;(0)", True),
        (-1.5, "0.0;(0)", False),
        (0, "0;(0);0.0", True),
        (150.5, "[>100]0.0;0", True),
        (50.5, "[>100]0.0;0", False),
        (50.5, "[Red][<=100]0;0.0", False),
        (-0.5, "0;[<0]0.0;0", False),
    ],
)
def test_whether_a_number_is_shown_as_it_is(value: float, number_format: str, exact: bool) -> None:
    assert _shown_exactly(value, number_format) is exact


# --- table columns (bug 202) and texts that begin with `=` (bug 226) ------------------------


@pytest.mark.parametrize("column", ["Orders[Amount]", "Orders[[#Data],[Amount]]"])
def test_the_data_rows_of_a_column_keep_a_total_nobody_could_check(
    tmp_path: Path, column: str
) -> None:
    book = _book([["Item", "Amount"], ["x", 42], ["y", 64]], D1=f"=SUM({column})")
    book["S"].add_table(Table(displayName="Orders", ref="A1:B3"))
    path = _saved(book, tmp_path / "t.xlsx")
    _write(path, "A2", ["first"])
    before, opened = snapshot(path), open_workbook(path)
    opened["S"]["A3"] = "renamed"
    assert Precedents(opened, before, {}).unchanged(opened["S"]["D1"])
    opened["S"]["B3"] = 65
    assert not Precedents(opened, before, {}).unchanged(opened["S"]["D1"])


def test_a_number_between_texts_that_begin_with_an_equals_sign(tmp_path: Path) -> None:
    book = _book([["=type the rate here", "=A9*2"], [5, 7], ["=and the total here", "=A9*3"]])
    for cell in ("A1", "A3"):
        book["S"][cell].data_type = "s"

    found, _ = workbook_findings(_saved(book, tmp_path / "x.xlsx"))

    assert [f["where"]["cell"] for f in found if "typed number" in f["problem"]] == ["B2"]

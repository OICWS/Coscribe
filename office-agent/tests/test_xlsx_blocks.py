"""The engine-neutral block and object operations (decision 0011): parsing, the openpyxl
engine, the guard against lossy edits and the checker. Nothing here is offered to the model yet."""

from __future__ import annotations

import datetime as dt
import zipfile
from pathlib import Path
from typing import Any

import pytest
from lxml import etree
from openpyxl import Workbook, load_workbook

from coscribe.tools.office.xlsx.blocks import parse_blocks, parse_ops
from coscribe.tools.office.xlsx.build import modify_workbook, write_cells

_SPARKLINES = (
    '<extLst><ext uri="{05C60535-1F16-4fd2-B633-F4F36F0B64E0}" '
    'xmlns:x14="http://schemas.microsoft.com/office/spreadsheetml/2009/9/main">'
    '<x14:sparklineGroups xmlns:xm="http://schemas.microsoft.com/office/excel/2006/main">'
    "<x14:sparklineGroup><x14:sparklines><x14:sparkline><xm:f>Data!B2:B4</xm:f>"
    "<xm:sqref>C2</xm:sqref></x14:sparkline></x14:sparklines></x14:sparklineGroup>"
    "</x14:sparklineGroups></ext></extLst></worksheet>"
)


def _table(path: Path) -> Path:
    """A user's small table: a styled header and money in column B."""
    from openpyxl.styles import Font

    book = Workbook()
    sheet = book.active
    sheet.title = "Data"
    sheet.append(["Item", "Amount"])
    sheet["A1"].font = sheet["B1"].font = Font(bold=True)
    for item, amount in [("Rent", 1500), ("Food", 320), ("Travel", 80)]:
        sheet.append([item, amount])
    for row in range(2, 5):
        sheet.cell(row, 2).number_format = '"$"#,##0'
    book.save(path)
    return path


def _with_sparklines(path: Path) -> Path:
    patched = path.with_name("sparkline.xlsx")
    with zipfile.ZipFile(path) as source, zipfile.ZipFile(patched, "w") as target:
        for item in source.infolist():
            data = source.read(item.filename)
            if item.filename == "xl/worksheets/sheet1.xml":
                data = data.replace(b"</worksheet>", _SPARKLINES.encode())
            target.writestr(item, data)
    return patched


# --- parsing -----------------------------------------------------------------------------


def test_a_cell_takes_the_block_column_row_and_own_styles_in_that_order() -> None:
    (block,) = parse_blocks(
        [
            {
                "sheet": "S",
                "at": "B2",
                "style": {"size": 10},
                "col_styles": [{"num": "0.0"}],
                "row_styles": ["head"],
                "rows": [[{"v": 1, "s": {"color": "#ff0000"}}]],
            }
        ],
        styles={"head": {"bold": True, "num": "0%"}},
    )

    assert (block.row, block.col) == (2, 2)
    assert block.cells[0][0].style == {"size": 10, "num": "0%", "bold": True, "color": "FF0000"}


def test_a_single_cell_style_on_its_block_is_applied_and_checked(tmp_path: Path) -> None:
    path = _table(tmp_path / "t.xlsx")
    label = {"sheet": "Data", "at": "A5", "rows": [["Total"]], "s": "label"}
    result = write_cells(path, [label], {"label": {"bold": True}})
    assert load_workbook(path)["Data"]["A5"].font.bold
    assert "A5 Total (bold)" in result["saved_layout"]["Data"]
    with pytest.raises(ValueError, match="no style named"):
        parse_blocks([label])
    with pytest.raises(ValueError, match="style"):
        parse_blocks([{**label, "rows": [["Total", 10]]}])


def test_formulas_are_normalised_and_a_formula_object_gets_its_equals_sign() -> None:
    (block,) = parse_blocks([{"sheet": "S", "rows": [["=XLOOKUP(1,A:A,B:B)", {"f": "A1*2"}]]}])

    assert [cell.value for cell in block.cells[0]] == ["=_xlfn.XLOOKUP(1,A:A,B:B)", "=A1*2"]


def test_an_iso_date_becomes_a_real_date_and_other_text_stays_text() -> None:
    (block,) = parse_blocks([{"sheet": "S", "rows": [["2026-01-05", "2026-01-05 09:30", "5 Jan"]]}])

    assert [cell.value for cell in block.cells[0]] == [
        dt.date(2026, 1, 5),
        dt.datetime(2026, 1, 5, 9, 30),
        "5 Jan",
    ]


@pytest.mark.parametrize(
    ("blocks", "message"),
    [
        ([{"sheet": "S", "rows": [[1]], "style": {"glow": True}}], "unknown or invalid"),
        ([{"sheet": "S", "rows": [[1]], "style": "nope"}], "no style named"),
        ([{"sheet": "a/b", "rows": [[1]]}], "sheet name"),
        ([{"sheet": "S", "at": "B0", "rows": [[1]]}], "not a cell address"),
        ([{"sheet": "S", "rows": [[{"v": 1, "f": "=1"}]]}], "`v` or `f`"),
        ([{"sheet": "S", "at": "A5", "rows": [[1], [2]], "fill_down_to": 5}], "below"),
        ([{"sheet": "S", "rows": [["=FILTER(A:A,B:B>1)"]]}], "FILTER"),
        ([{"sheet": "S", "rows": [[1]], "like": "A1", "like_row": 1}], "`like_row`"),
        ([{"sheet": "S", "rows": [["2026-02-30"]]}], "not one"),
        ([{"sheet": "S", "rows": [[1]], "row_styles": "head"}], "by position"),
    ],
)
def test_a_bad_block_is_refused_before_anything_is_written(blocks: list, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        parse_blocks(blocks)


@pytest.mark.parametrize(
    ("field", "bad"),
    [("row_styles", [[{"s": "head"}]]), ("col_styles", [{"0": {"like": "C2"}}])],
)
def test_a_nested_style_refusal_shows_a_working_replacement(field: str, bad: list) -> None:
    block = {"sheet": "Data", "at": "D2", "rows": [[42]], field: bad}
    with pytest.raises(ValueError) as refused:
        parse_blocks([block])
    assert f"blocks[0].{field}[0]" in str(refused.value)
    assert f'"{field}": [{{"bold": true}}]' in str(refused.value)
    (fixed,) = parse_blocks([{**block, field: [{"bold": True}]}])
    assert fixed.cells[0][0].style == {"bold": True}


@pytest.mark.parametrize(
    ("ops", "message"),
    [
        ([{"op": "chart", "sheet": "S", "kind": "donut", "source": "A1:B3", "at": "D2"}], "kind"),
        ([{"op": "chart", "sheet": "S", "kind": "line"}], "missing"),
        ([{"op": "freeze", "sheet": "S", "colour": "red"}], "unknown"),
        ([{"op": "validation", "sheet": "S", "range": "C2"}], "`list`"),
        ([{"op": "explode"}], "`op` is one of"),
    ],
)
def test_a_bad_operation_is_refused(ops: list, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        parse_ops(ops)


# --- writing -----------------------------------------------------------------------------


def test_a_new_workbook_gets_its_values_styles_and_notes(tmp_path: Path) -> None:
    path = tmp_path / "new.xlsx"

    report = write_cells(
        path,
        [
            {
                "sheet": "Summary",
                "row_styles": [{"bold": True, "fill": "1F3864", "color": "FFFFFF"}],
                "rows": [["Region", "Sales"], ["East", {"v": 1200, "note": "From the ERP"}]],
            }
        ],
    )

    sheet = load_workbook(path)["Summary"]
    assert report["saved_as_copy"] is False
    assert load_workbook(path).sheetnames == ["Summary"]
    assert sheet["A1"].font.bold and sheet["A1"].fill.fgColor.rgb.endswith("1F3864")
    assert sheet["B2"].value == 1200 and sheet["B2"].comment.text == "From the ERP"


def test_a_workbook_with_a_note_still_gets_its_formula_values(tmp_path: Path) -> None:
    path = tmp_path / "noted.xlsx"

    report = write_cells(
        path,
        [
            {
                "sheet": "S",
                "rows": [[{"v": 2, "note": "a note"}, 3, "=A1+B1"]],
            }
        ],
    )

    assert report["formula_results"] == {"S!C1": 5}
    assert load_workbook(path, data_only=True)["S"]["C1"].value == 5
    assert load_workbook(path)["S"]["A1"].comment.text == "a note"


def test_a_text_cell_that_reads_like_a_formula_is_not_listed_as_one(tmp_path: Path) -> None:
    path = tmp_path / "text.xlsx"

    report = write_cells(
        path, [{"sheet": "S", "rows": [[{"v": "=001", "text": True}, 4, "=B1*2"]]}]
    )

    assert report["formula_results"] == {"S!C1": 8}
    assert report["formulas_not_listed"] == 0


def test_cells_that_hold_something_else_are_not_overwritten_unless_asked(tmp_path: Path) -> None:
    path = _table(tmp_path / "t.xlsx")
    block = [{"sheet": "Data", "at": "B2", "rows": [[1600]]}]

    with pytest.raises(ValueError, match="already hold"):
        write_cells(path, block)
    write_cells(path, [{"sheet": "Data", "at": "B2", "rows": [[1500]]}])
    write_cells(path, block, overwrite=True)

    assert load_workbook(path)["Data"]["B2"].value == 1600


def test_like_fits_a_new_column_to_its_neighbour_without_resizing_existing_ones(
    tmp_path: Path,
) -> None:
    path = _table(tmp_path / "t.xlsx")
    book = load_workbook(path)
    sheet = book["Data"]
    sheet.column_dimensions["B"].width = 18
    sheet.column_dimensions["D"].width = 14
    sheet["E7"] = "existing"
    book.save(path)
    result = write_cells(
        path,
        [
            {"sheet": "Data", "at": "C1", "rows": [["Net"]], "like": "B1"},
            {"sheet": "Data", "at": "C2", "rows": [["=B2*2"]], "like": "B2", "fill_down_to": 4},
            {"sheet": "Data", "at": "D1", "rows": [["Old"]], "like": "C1"},
            {"sheet": "Data", "at": "E1", "rows": [["Note"]], "like": "D1"},
        ],
    )
    saved = load_workbook(path)["Data"]
    assert saved.column_dimensions["C"].width == 18
    assert saved.column_dimensions["D"].width == 14
    assert "E" not in saved.column_dimensions
    assert "C=18" in result["saved_layout"]["Data"]
    assert "C1 Net (bold)" in result["saved_layout"]["Data"]


def test_fill_down_moves_each_formula_with_its_row_and_like_copies_a_cells_look(
    tmp_path: Path,
) -> None:
    path = _table(tmp_path / "t.xlsx")

    write_cells(
        path,
        [{"sheet": "Data", "at": "C2", "like": "B2", "rows": [["=B2*2"]], "fill_down_to": 4}],
    )

    sheet = load_workbook(path)["Data"]
    assert [sheet.cell(r, 3).value for r in (2, 3, 4)] == ["=B2*2", "=B3*2", "=B4*2"]
    assert sheet["C4"].number_format == '"$"#,##0'


def test_fill_down_checks_every_destination_before_saving(tmp_path: Path) -> None:
    path = _table(tmp_path / "existing.xlsx")
    book = load_workbook(path)
    book["Data"]["C3"] = "=B3*2"
    book["Data"]["C4"] = "keep"
    book.save(path)
    before = path.read_bytes()
    blocks = [{"sheet": "Data", "at": "C2", "rows": [["=B2*2"]], "fill_down_to": 4}]

    with pytest.raises(ValueError, match=r"1 cells already hold.*Data!C4"):
        write_cells(path, blocks)
    assert path.read_bytes() == before

    write_cells(path, blocks, overwrite=True)
    write_cells(path, blocks)
    assert load_workbook(path)["Data"]["C4"].value == "=B4*2"


@pytest.mark.parametrize(("existing", "proposed"), [(1, True), ("=1", {"v": "=1", "text": True})])
def test_overwrite_checks_the_excel_cell_type(tmp_path: Path, existing: Any, proposed: Any) -> None:
    path = _table(tmp_path / "types.xlsx")
    book = load_workbook(path)
    book["Data"]["C3"] = existing
    book.save(path)
    with pytest.raises(ValueError, match=r"Data!C3"):
        write_cells(path, [{"sheet": "Data", "at": "C2", "rows": [[proposed]], "fill_down_to": 3}])


def test_repeating_a_date_fill_accepts_midnight_but_keeps_an_existing_time(tmp_path: Path) -> None:
    path = tmp_path / "dates.xlsx"
    blocks = [{"sheet": "Dates", "rows": [["2026-03-04"]], "fill_down_to": 2}]
    write_cells(path, blocks)
    write_cells(path, blocks)

    book = load_workbook(path)
    book["Dates"]["A2"] = dt.datetime(2026, 3, 4, 9, 30)
    book.save(path)
    with pytest.raises(ValueError, match=r"1 cells already hold.*Dates!A2"):
        write_cells(path, blocks)


def test_partial_style_edits_keep_existing_excel_formatting(tmp_path: Path) -> None:
    from openpyxl.styles import Alignment, Border, Font, Side

    path = _table(tmp_path / "styles.xlsx")
    book = load_workbook(path)
    cell = book["Data"]["A2"]
    cell.font = Font(name="Calibri", scheme="minor", charset=134)
    cell.alignment = Alignment(readingOrder=2, textRotation=12)
    cell.border = Border(diagonal=Side(style="thin"), diagonalUp=True)
    book.save(path)

    write_cells(
        path,
        [
            {
                "sheet": "Data",
                "at": "A2",
                "rows": [["Rent"]],
                "style": {"bold": True, "wrap": True, "border": {"bottom": "thick"}},
            }
        ],
    )
    modify_workbook(path, [{"op": "checkboxes", "sheet": "Data", "range": "A2", "link": "D2"}])

    saved = load_workbook(path)["Data"]["A2"]
    assert saved.font.bold and saved.font.scheme == "minor" and saved.font.charset == 134
    assert saved.border.bottom.style == "thick" and saved.border.diagonal.style == "thin"
    assert saved.border.diagonalUp and saved.alignment.wrap_text and saved.alignment.indent == 2
    assert saved.alignment.readingOrder == 2 and saved.alignment.textRotation == 12


@pytest.mark.usefixtures("workbook_rebuild")
def test_an_edit_saves_the_users_file_with_openpyxl_and_recalculates_on_open(
    tmp_path: Path,
) -> None:
    path = _table(tmp_path / "t.xlsx")

    write_cells(path, [{"sheet": "Data", "at": "A5", "like_row": 4, "rows": [["Gym", 45]]}])

    with zipfile.ZipFile(path) as archive:
        assert b'fullCalcOnLoad="1"' in archive.read("xl/workbook.xml")


@pytest.mark.usefixtures("workbook_rebuild")
def test_an_edit_that_would_lose_sparklines_goes_to_a_copy(tmp_path: Path) -> None:
    path = _with_sparklines(_table(tmp_path / "t.xlsx"))
    original = path.read_bytes()

    report = write_cells(path, [{"sheet": "Data", "at": "A5", "rows": [["Gym", 45]]}])

    assert path.read_bytes() == original
    assert report["saved_as_copy"] is True
    assert Path(report["path"]).name == "sparkline (coscribe).xlsx"
    assert any("Sparkline" in lost for lost in report["lost_if_saved_over_original"])


@pytest.mark.parametrize("cell", [["=B2*2"], [{"v": 7, "s": {"bold": True}}]])
def test_a_formula_or_a_look_keeps_sparklines_in_the_users_own_file(
    tmp_path: Path, cell: list[Any]
) -> None:
    path = _with_sparklines(_table(tmp_path / "t.xlsx"))
    result = write_cells(path, [{"sheet": "Data", "at": "D2", "rows": [cell]}])
    assert not result["saved_as_copy"]
    with zipfile.ZipFile(path) as z:
        assert b"<xm:f>Data!B2:B4</xm:f>" in z.read("xl/worksheets/sheet1.xml")


@pytest.mark.usefixtures("workbook_rebuild")
def test_one_cell_write_keeps_the_sparkline_in_the_guarded_copy(tmp_path: Path) -> None:
    from lxml import etree

    from coscribe.tools.office.xlsx import SpreadsheetToolkit

    path = _with_sparklines(_table(tmp_path / "t.xlsx"))
    before = path.read_bytes()
    overview = SpreadsheetToolkit(tmp_path).read_xlsx(path.name)
    assert "Sparkline Group extension" in overview and "guarded copy" in overview
    assert path.read_bytes() == before
    result = write_cells(path, [{"sheet": "Data", "at": "D2", "rows": [["=B2*2"]]}])
    assert path.read_bytes() == before
    assert result["saved_as_copy"]
    assert result["formula_results"]["Data!D2"] == 3000
    assert "D2 =B2*2" in result["saved_layout"]["Data"]
    with zipfile.ZipFile(result["path"]) as z:
        sheet = etree.fromstring(z.read("xl/worksheets/sheet1.xml"))
    (sparkline,) = sheet.findall("./{*}extLst/{*}ext/{*}sparklineGroups//{*}sparkline")
    assert sparkline.findtext("{*}f") == "Data!B2:B4"
    assert sparkline.findtext("{*}sqref") == "C2"
    assert result["retained_in_copy"] == ["Sparkline Group extension"]
    assert result["lost_in_copy"] == []


def test_the_objects_land_where_the_operations_say(tmp_path: Path) -> None:
    path = _table(tmp_path / "t.xlsx")

    result = modify_workbook(
        path,
        [
            {"op": "add_sheet", "name": "Lists", "tab_color": "00B050"},
            {
                "op": "chart",
                "sheet": "Data",
                "kind": "column",
                "source": "A1:B4",
                "at": "E2",
                "title": "Spend",
                "colors": ["1F3864"],
            },
            {"op": "conditional", "sheet": "Data", "range": "B2:B4", "rule": "data_bar"},
            {"op": "validation", "sheet": "Data", "range": "C2:C4", "list": ["Yes", "No"]},
            {"op": "print", "sheet": "Data", "landscape": True, "fit_width": 1},
            {"op": "freeze", "sheet": "Data", "at": "A2"},
            {"op": "name", "name": "Total", "ref": "Data!$B$2:$B$4"},
            {"op": "cols", "sheet": "Data", "cols": "A", "width": 20},
        ],
    )

    book = load_workbook(path)
    sheet = book["Data"]
    assert book.sheetnames == ["Data", "Lists"]
    assert len(sheet._charts) == 1 and sheet.freeze_panes == "A2"
    assert sheet.conditional_formatting and sheet.data_validations.dataValidation
    assert 'C2:C4 list "Yes,No"' in result["saved_layout"]["Data"]
    assert sheet.page_setup.orientation == "landscape" and "Total" in book.defined_names
    assert sheet.column_dimensions["A"].width == 20


# --- the checker -------------------------------------------------------------------------


def test_a_row_added_without_the_tables_look_is_reported(tmp_path: Path) -> None:
    path = _table(tmp_path / "t.xlsx")

    plain = write_cells(path, [{"sheet": "Data", "at": "A5", "rows": [["Gym", 45]]}])
    matched = write_cells(
        path, [{"sheet": "Data", "at": "A6", "like_row": 4, "rows": [["Books", 30]]}]
    )

    assert any("Data!B5" in finding for finding in plain["findings"])
    assert not any("Data!B6" in finding for finding in matched["findings"])


def test_the_first_row_under_a_header_is_not_compared_with_the_header(tmp_path: Path) -> None:
    path = tmp_path / "h.xlsx"
    write_cells(path, [{"sheet": "S", "row_styles": [{"bold": True}], "rows": [["Status"]]}])

    report = write_cells(path, [{"sheet": "S", "at": "A2", "rows": [["Open"], ["Done"]]}])

    assert report["findings"] == []


def test_a_typed_number_between_formulas_is_reported(tmp_path: Path) -> None:
    report = write_cells(
        tmp_path / "p.xlsx",
        [{"sheet": "S", "rows": [[1, "=A1*2"], [2, 4], [3, "=A3*2"]]}],
    )

    assert report["findings"] == ["S!B2 is a typed number between formulas"]


def test_a_number_too_wide_for_its_column_and_a_chart_over_data_are_reported(
    tmp_path: Path,
) -> None:
    path = tmp_path / "w.xlsx"
    write_cells(path, [{"sheet": "S", "rows": [["Label", 1], ["x", 2]]}])
    modify_workbook(path, [{"op": "cols", "sheet": "S", "cols": "B", "width": 3}])

    report = write_cells(path, [{"sheet": "S", "at": "B3", "rows": [[123456789]]}])
    charted = modify_workbook(
        path, [{"op": "chart", "sheet": "S", "kind": "line", "source": "A1:B2", "at": "A1"}]
    )

    assert not any("B3 prints as ###" in f for f in report["findings"])  # widened for it
    assert any("chart covers" in f for f in charted["findings"])


# --- computed values ----------------------------------------------------------------------


def test_each_formula_written_comes_back_with_its_value(tmp_path: Path) -> None:
    path = tmp_path / "f.xlsx"

    report = write_cells(path, [{"sheet": "S", "rows": [[2, 3, "=A1*B1", "=1/0"]]}])

    assert report["formula_results"] == {"S!C1": 6, "S!D1": "#DIV/0!"}
    assert report["recalc"]["total_errors"] == 1
    with zipfile.ZipFile(path) as archive:
        assert b"<v>6</v>" in archive.read("xl/worksheets/sheet1.xml")


def test_an_edited_file_carries_its_values_and_still_recalculates_on_open(
    tmp_path: Path,
) -> None:
    path = _table(tmp_path / "t.xlsx")

    report = write_cells(path, [{"sheet": "Data", "at": "B5", "rows": [["=SUM(B2:B4)"]]}])

    assert report["formula_results"] == {"Data!B5": 1900}
    assert load_workbook(path, data_only=True)["Data"]["B5"].value == 1900
    assert load_workbook(path)["Data"]["B5"].value == "=SUM(B2:B4)"
    with zipfile.ZipFile(path) as archive:
        assert b'fullCalcOnLoad="1"' in archive.read("xl/workbook.xml")


def test_a_text_result_and_a_boolean_keep_their_types(tmp_path: Path) -> None:
    path = tmp_path / "f.xlsx"

    write_cells(path, [{"sheet": "S", "rows": [["a", '=A1&"b"', "=1>0"]]}])

    values = load_workbook(path, data_only=True)["S"]
    assert values["B1"].value == "ab" and values["C1"].value is True


# --- the tools ---------------------------------------------------------------------------


def _block_tools(root: Path) -> dict[str, Any]:
    from coscribe.tools.office.xlsx import build_spreadsheet_tools

    return {tool.__name__: tool for tool in build_spreadsheet_tools(root)}


def test_a_csv_is_copied_into_a_block_with_numbers_as_numbers(tmp_path: Path) -> None:
    (tmp_path / "data.csv").write_text("Region,Sales\nEast,1200\nWest,980.5\n", encoding="utf-8")

    report = _block_tools(tmp_path)["WriteCells"](
        path="out/book.xlsx", blocks=[{"sheet": "Data", "from_csv": "data.csv"}]
    )

    sheet = load_workbook(tmp_path / "out" / "book.xlsx")["Data"]
    assert report["path"] == "out/book.xlsx"
    assert [[c.value for c in row] for row in sheet.iter_rows()] == [
        ["Region", "Sales"],
        ["East", 1200],
        ["West", 980.5],
    ]


def test_the_tools_stay_inside_the_workspace(tmp_path: Path) -> None:
    tools = _block_tools(tmp_path / "ws")

    with pytest.raises(Exception, match="outside|not allowed|workspace"):
        tools["WriteCells"](path="../escape.xlsx", blocks=[{"sheet": "S", "rows": [[1]]}])
    with pytest.raises(Exception, match="outside|not allowed|workspace"):
        tools["WriteCells"](path="a.xlsx", blocks=[{"sheet": "S", "from_csv": "../x.csv"}])


def test_every_series_of_a_chart_gets_a_colour_so_none_is_drawn_invisibly(tmp_path: Path) -> None:
    path = _table(tmp_path / "t.xlsx")

    modify_workbook(
        path,
        [{"op": "chart", "sheet": "Data", "kind": "line", "source": "A1:B4", "at": "E2"}],
    )

    with zipfile.ZipFile(path) as archive:
        chart = archive.read("xl/charts/chart1.xml").decode()
    assert "1F4E79" in chart


def test_a_chart_carries_its_values_for_a_reader_that_does_not_recalculate(tmp_path: Path) -> None:
    path = _table(tmp_path / "t.xlsx")

    modify_workbook(
        path, [{"op": "chart", "sheet": "Data", "kind": "pie", "source": "A1:B4", "at": "E2"}]
    )

    with zipfile.ZipFile(path) as archive:
        pie = archive.read("xl/charts/chart1.xml").decode()
    assert "<numCache>" in pie and "<v>1500</v>" in pie and "<v>80</v>" in pie
    assert "<strCache>" in pie and "<v>Rent</v>" in pie and "<v>Amount</v>" in pie


def test_a_pies_labels_name_each_slice_and_give_its_percent(tmp_path: Path) -> None:
    path = _table(tmp_path / "t.xlsx")

    modify_workbook(
        path,
        [
            {
                "op": "chart",
                "sheet": "Data",
                "kind": "pie_of_pie",
                "source": "A1:B4",
                "at": "E2",
                "labels": True,
                "split": 2,
            },
            {
                "op": "chart",
                "sheet": "Data",
                "kind": "column",
                "source": "A1:B4",
                "at": "E20",
                "labels": True,
            },
        ],
    )

    with zipfile.ZipFile(path) as archive:
        pie = archive.read("xl/charts/chart1.xml").decode()
        column = archive.read("xl/charts/chart2.xml").decode()
    assert '<showCatName val="1"/>' in pie and '<showPercent val="1"/>' in pie
    assert '<showVal val="0"/>' in pie
    assert '<showVal val="1"/>' in column and '<showPercent val="0"/>' in column


def test_a_series_of_formulas_carries_the_evaluated_values(tmp_path: Path) -> None:
    path = _table(tmp_path / "t.xlsx")
    write_cells(path, [{"sheet": "Data", "at": "C1", "rows": [["Twice"]]}])
    write_cells(path, [{"sheet": "Data", "at": "C2", "rows": [["=B2*2"]], "fill_down_to": 4}])

    modify_workbook(
        path, [{"op": "chart", "sheet": "Data", "kind": "column", "source": "A1:C4", "at": "E2"}]
    )

    with zipfile.ZipFile(path) as archive:
        chart = archive.read("xl/charts/chart1.xml").decode()
    assert chart.count("<numCache>") == 2 and "<v>1500</v>" in chart
    assert "<v>3000</v>" in chart and "<v>640</v>" in chart


def test_a_chart_follows_its_cells_when_they_change_later(tmp_path: Path) -> None:
    path = _table(tmp_path / "t.xlsx")
    modify_workbook(
        path, [{"op": "chart", "sheet": "Data", "kind": "pie", "source": "A1:B4", "at": "E2"}]
    )

    write_cells(path, [{"sheet": "Data", "at": "B2", "rows": [[1600]]}], overwrite=True)
    write_cells(path, [{"sheet": "Data", "at": "B3", "rows": [["=B2/5"]]}], overwrite=True)

    with zipfile.ZipFile(path) as archive:
        pie = archive.read("xl/charts/chart1.xml").decode()
    assert "<v>1500</v>" not in pie and "<numCache>" in pie
    assert "<v>320</v>" in pie and "<v>1600</v>" in pie


def test_a_chart_on_a_sheet_with_an_apostrophe_in_its_name_is_made(tmp_path: Path) -> None:
    path = _table(tmp_path / "t.xlsx")
    book = load_workbook(path)
    book["Data"].title = "O'Brien"
    book.save(path)

    modify_workbook(
        path, [{"op": "chart", "sheet": "O'Brien", "kind": "pie", "source": "A1:B4", "at": "E2"}]
    )

    with zipfile.ZipFile(path) as archive:
        assert "<v>1500</v>" in archive.read("xl/charts/chart1.xml").decode()


def test_reading_a_workbook_shows_its_layout(tmp_path: Path) -> None:
    from coscribe.tools.office.xlsx.toolkit import SpreadsheetToolkit

    path = _table(tmp_path / "t.xlsx")
    write_cells(path, [{"sheet": "Data", "at": "C2", "rows": [["=B2*2"]], "fill_down_to": 4}])
    modify_workbook(path, [{"op": "freeze", "sheet": "Data", "at": "A2"}])

    text = SpreadsheetToolkit(tmp_path).read_xlsx("t.xlsx")

    assert "header row 1 (bold)" in text and "frozen at A2" in text
    assert 'B2:B4 format "$"#,##0' in text
    assert "C2:C4; 3 formulas, first C2 =B2*2" in text


def test_data_labels_show_the_value_only(tmp_path: Path) -> None:
    path = _table(tmp_path / "t.xlsx")

    modify_workbook(
        path,
        [
            {
                "op": "chart",
                "sheet": "Data",
                "kind": "column",
                "source": "A1:B4",
                "at": "E2",
                "labels": True,
            }
        ],
    )

    with zipfile.ZipFile(path) as archive:
        chart = archive.read("xl/charts/chart1.xml").decode()
    assert '<showVal val="1"/>' in chart and '<showSerName val="0"/>' in chart
    assert '<showCatName val="0"/>' in chart


def _chart_xml(path: Path) -> str:
    with zipfile.ZipFile(path) as archive:
        return archive.read("xl/charts/chart1.xml").decode()


def test_a_line_series_is_coloured_on_its_line_and_every_series_gets_a_colour(
    tmp_path: Path,
) -> None:
    path = tmp_path / "c.xlsx"
    header = ["Month", *[f"S{i}" for i in range(10)]]
    write_cells(path, [{"sheet": "S", "rows": [header, ["Jan", *range(10)], ["Feb", *range(10)]]}])

    modify_workbook(
        path,
        [
            {
                "op": "chart",
                "sheet": "S",
                "kind": "line",
                "source": "A1:K3",
                "at": "A6",
                "colors": ["111111"],
            }
        ],
    )

    chart = _chart_xml(path)
    assert chart.count("<a:ln") >= 10 and '<a:solidFill><a:srgbClr val="111111"' in chart
    assert chart.count("srgbClr") >= 10
    assert "1F4E79" not in chart.split("111111")[0]


def test_a_pie_takes_the_callers_colours_slice_by_slice(tmp_path: Path) -> None:
    path = _table(tmp_path / "t.xlsx")

    modify_workbook(
        path,
        [
            {
                "op": "chart",
                "sheet": "Data",
                "kind": "pie",
                "source": "A1:B4",
                "at": "E2",
                "colors": ["AA0000", "00AA00", "0000AA"],
            }
        ],
    )

    chart = _chart_xml(path)
    assert chart.count("<dPt>") == 3 and "00AA00" in chart


def test_a_csv_keeps_its_blank_lines_reads_gbk_and_never_runs_a_formula(tmp_path: Path) -> None:
    (tmp_path / "d.csv").write_bytes('区域,备注\n华东,=HYPERLINK("x")\n\n华南,1\n'.encode("gbk"))

    _block_tools(tmp_path)["WriteCells"](
        path="b.xlsx", blocks=[{"sheet": "S", "from_csv": "d.csv"}]
    )

    sheet = load_workbook(tmp_path / "b.xlsx")["S"]
    assert sheet["B2"].value == '=HYPERLINK("x")' and sheet["B2"].data_type == "s"
    assert sheet["A3"].value is None and sheet["A4"].value == "华南" and sheet["B4"].value == 1


def test_a_block_gives_rows_or_a_csv_not_both(tmp_path: Path) -> None:
    (tmp_path / "d.csv").write_text("a\n1\n", encoding="utf-8")

    with pytest.raises(ValueError, match="not both"):
        _block_tools(tmp_path)["WriteCells"](
            path="b.xlsx", blocks=[{"sheet": "S", "from_csv": "d.csv", "rows": [["a"]]}]
        )


def test_the_layout_of_a_sheet_without_values_or_with_a_theme_fill_reads(tmp_path: Path) -> None:
    from openpyxl.styles import PatternFill
    from openpyxl.styles.colors import Color

    from coscribe.tools.office.xlsx.toolkit import SpreadsheetToolkit

    book = Workbook()
    book.active["B3"].fill = PatternFill("solid", fgColor=Color(theme=4))
    book.create_sheet("T")["A1"] = "Head"
    book["T"]["A1"].fill = PatternFill("solid", fgColor=Color(theme=4))
    book.save(tmp_path / "x.xlsx")

    text = SpreadsheetToolkit(tmp_path).read_xlsx("x.xlsx")

    assert "fill theme colour 4" in text


def _survey(path: Path) -> Path:
    """Items scored twice, the x values in the later column, as a quadrant chart's data."""
    book = Workbook()
    sheet = book.active
    sheet.title = "Data"
    sheet.append(["Item", "Importance", "Satisfaction"])
    for row in [("Cleaning", 4.2, 3.7), ("Repairs", 4.0, 3.5), ("Signs", 3.7, 3.8)]:
        sheet.append(list(row))
    book.calculation = None
    book.save(path)
    return path


_QUADRANT = {
    "op": "chart",
    "sheet": "Data",
    "kind": "scatter",
    "source": "B1:B4",
    "x": "C2:C4",
    "at": "E2",
    "x_title": "Satisfaction",
    "y_title": "Importance",
    "point_labels": "A2:A4",
    "legend": False,
    "gridlines": False,
    "font": {"size": 9, "latin": "Times New Roman", "east_asian": "SimSun"},
    "x_min": 3.4,
    "x_max": 3.9,
    "y_min": 3.6,
    "y_max": 4.3,
    "x_cross": 3.6,
    "y_cross": 3.95,
}


def test_a_quadrant_chart_names_its_points_and_crosses_its_axes_at_the_means(tmp_path: Path):
    path = _survey(tmp_path / "s.xlsx")

    modify_workbook(path, [_QUADRANT])

    with zipfile.ZipFile(path) as archive:
        chart = archive.read("xl/charts/chart1.xml").decode()
    assert "<xVal><numRef><f>'Data'!$C$2:$C$4</f>" in chart
    assert "<yVal><numRef><f>'Data'!$B$2:$B$4</f>" in chart
    assert all(f"<a:t>{name}</a:t>" in chart for name in ("Cleaning", "Repairs", "Signs"))
    assert '<crossesAt val="3.6"' in chart and '<crossesAt val="3.95"' in chart
    assert '<axPos val="b"' in chart and "<legend>" not in chart and "majorGridlines" not in chart
    assert 'typeface="Times New Roman"' in chart and 'sz="900"' in chart
    assert '<symbol val="circle"' in chart


def test_point_names_survive_a_later_change_to_the_workbook(tmp_path: Path):
    path = _survey(tmp_path / "s.xlsx")
    modify_workbook(path, [_QUADRANT])

    write_cells(path, [{"sheet": "Data", "at": "A6", "rows": [["note"]]}])

    with zipfile.ZipFile(path) as archive:
        chart = archive.read("xl/charts/chart1.xml").decode()
    assert "<a:t>Cleaning</a:t>" in chart and "<a:t>Signs</a:t>" in chart


def test_x_values_are_only_for_a_scatter_chart_and_must_match_its_length(tmp_path: Path):
    path = _survey(tmp_path / "s.xlsx")
    with pytest.raises(ValueError, match="scatter"):
        modify_workbook(path, [{**_QUADRANT, "kind": "line"}])
    with pytest.raises(ValueError, match="as long as"):
        modify_workbook(path, [{**_QUADRANT, "x": "C2:C3"}])


def test_a_workbook_saved_without_calculation_settings_can_be_changed(tmp_path: Path):
    path = _survey(tmp_path / "s.xlsx")
    assert load_workbook(path).calculation is None

    modify_workbook(path, [{"op": "freeze", "sheet": "Data", "at": "A2"}])

    assert load_workbook(path).active.freeze_panes == "A2"


def _charts(path: Path) -> list[str]:
    with zipfile.ZipFile(path) as archive:
        return sorted(n for n in archive.namelist() if n.startswith("xl/charts/chart"))


def test_a_chart_redone_at_the_same_cell_replaces_the_one_there(tmp_path: Path):
    path = _survey(tmp_path / "s.xlsx")
    modify_workbook(path, [_QUADRANT])

    modify_workbook(path, [{**_QUADRANT, "x_title": "Satisfaction (points)"}])
    modify_workbook(path, [{**_QUADRANT, "at": "E20"}])

    assert len(_charts(path)) == 2
    with zipfile.ZipFile(path) as archive:
        texts = "".join(archive.read(n).decode() for n in _charts(path))
    assert "Satisfaction (points)" in texts and texts.count("<a:t>Satisfaction</a:t>") == 1


def test_delete_chart_removes_one_chart_or_every_chart_on_a_sheet(tmp_path: Path):
    path = _survey(tmp_path / "s.xlsx")
    modify_workbook(path, [_QUADRANT, {**_QUADRANT, "at": "E20"}])

    modify_workbook(path, [{"op": "delete_chart", "sheet": "Data", "at": "$E$20"}])
    assert len(_charts(path)) == 1
    with pytest.raises(ValueError, match=r"No chart on 'Data' at H1; its charts stand at \['E2'\]"):
        modify_workbook(path, [{"op": "delete_chart", "sheet": "Data", "at": "H1"}])

    modify_workbook(path, [{"op": "delete_chart", "sheet": "Data"}])
    assert _charts(path) == []


def _report(path: Path) -> Path:
    """Periods down column A and four measures beside them, one sheet; charts go on another."""
    book = Workbook()
    sheet = book.active
    sheet.title = "Data"
    sheet.append(["Period", "Gross", "Net", "ROE", "Debt"])
    for year, values in [
        ("2021", (30, 8, 12, 41)),
        ("2022", (32, 9, 13, 40)),
        ("2023", (35, 10, 15, 38)),
    ]:
        sheet.append([year, *values])
    book.create_sheet("Charts")
    book.save(path)
    return path


def test_a_chart_on_another_sheet_charts_chosen_columns_of_the_table_itself(tmp_path: Path):
    path = _report(tmp_path / "r.xlsx")

    modify_workbook(
        path,
        [
            {
                "op": "chart",
                "sheet": "Charts",
                "kind": "line",
                "source": "Data!A1:E4",
                "at": "A1",
                "columns": ["D"],
            },
            {
                "op": "chart",
                "sheet": "Charts",
                "kind": "column",
                "source": "Data!A1:E4",
                "at": "A20",
                "columns": ["B", "C"],
            },
        ],
    )

    with zipfile.ZipFile(path) as archive:
        first, second = (archive.read(n).decode() for n in _charts(path))
    assert "'Data'!$D$2:$D$4" in first and "'Data'!$A$2:$A$4" in first and "$B$" not in first
    assert "'Data'!$B$2:$B$4" in second and "'Data'!$C$2:$C$4" in second and "$D$" not in second
    assert load_workbook(path)["Charts"].max_row == 1


def test_columns_outside_the_source_or_on_its_category_column_are_refused(tmp_path: Path):
    path = _report(tmp_path / "r.xlsx")
    op = {"op": "chart", "sheet": "Charts", "kind": "line", "source": "Data!A1:C4", "at": "A1"}
    for columns in (["D"], ["A"]):
        with pytest.raises(ValueError, match="not series columns"):
            modify_workbook(path, [{**op, "columns": columns}])


def test_a_table_laid_out_across_is_charted_by_rows_with_its_blank_cells_left_as_gaps(
    tmp_path: Path,
):
    book = Workbook()
    sheet = book.active
    sheet.title = "Heights"
    sheet.append(["Age", 11, 12, 13])
    sheet.append(["Height", 138, None, 152])
    path = tmp_path / "h.xlsx"
    book.save(path)
    op = {"op": "chart", "sheet": "Heights", "source": "A1:D2", "at": "A4", "by_rows": True}

    modify_workbook(path, [{**op, "kind": "scatter", "y_min": 0, "y_max": 200, "y_step": 50}])
    modify_workbook(path, [{**op, "kind": "column", "at": "A30"}])

    with zipfile.ZipFile(path) as archive:
        scatter, column = (archive.read(n).decode() for n in _charts(path))
    for chart in (scatter, column):
        assert "'Heights'!$B$1:$D$1" in chart and "'Heights'!$B$2:$D$2" in chart
        assert "'Heights'!A2<" in chart.replace("$", "")
    assert '<majorUnit val="50"/>' in scatter
    assert load_workbook(path)["Heights"]["C2"].value is None


def test_a_pie_of_pie_is_one_chart_whose_last_rows_make_the_second_pie(tmp_path: Path):
    book = Workbook()
    sheet = book.active
    sheet.title = "Costs"
    for row in (
        ["Item", "Share"],
        ["Pay", 0.45],
        ["Materials", 0.25],
        ["Travel", 0.15],
        ["Hotel", 0.1],
        ["Meals", 0.05],
    ):
        sheet.append(row)
    path = tmp_path / "c.xlsx"
    book.save(path)

    modify_workbook(
        path,
        [
            {
                "op": "chart",
                "sheet": "Costs",
                "kind": "pie_of_pie",
                "source": "A1:B6",
                "at": "D2",
                "split": 3,
                "labels": True,
            }
        ],
    )

    (chart,) = (zipfile.ZipFile(path).read(n).decode() for n in _charts(path))
    assert chart.count("<ofPieChart>") == 1 and "<pieChart>" not in chart
    assert '<ofPieType val="pie"/>' in chart
    assert '<splitType val="pos"/>' in chart and '<splitPos val="3"/>' in chart
    assert "<serLines" in chart and "<valAx>" not in chart
    # With no override, Excel supplies its native "Other" label.
    assert "<dLbl>" not in chart


@pytest.mark.parametrize("by_rows", [False, True])
def test_pie_of_pie_names_only_the_combined_slice(tmp_path: Path, by_rows: bool) -> None:
    from xml.etree import ElementTree as ET

    path = tmp_path / "costs.xlsx"
    book = Workbook()
    sheet = book.active
    rows = [("Item", "Cost"), ("Pay", 70), ("Hotel", 20), ("Meals", 10)]
    for row in zip(*rows, strict=True) if by_rows else rows:
        sheet.append(row)
    book.save(path)
    op = {
        "op": "chart",
        "sheet": "Sheet",
        "kind": "pie_of_pie",
        "at": "E2",
        "source": "A1:D2" if by_rows else "A1:B4",
        "by_rows": by_rows,
        "labels": not by_rows,
        "split": 2,
        "combined_label": "Travel & meals",
    }
    modify_workbook(path, [op])
    with zipfile.ZipFile(path) as archive:
        chart = ET.fromstring(archive.read("xl/charts/chart1.xml"))
    (label,) = chart.findall(".//{*}ofPieChart//{*}dLbl")
    assert label.find("{*}idx").get("val") == "3"
    assert label.findtext("{*}tx/{*}rich/{*}p/{*}r/{*}t") == "Travel & meals"
    assert label.find("{*}showCatName").get("val") == "0"
    assert chart.find(".//{*}splitPos").get("val") == "2"
    assert chart.find(".//{*}val//{*}ptCount").get("val") == "3"
    if not by_rows:
        assert chart.find(".//{*}ofPieChart/{*}dLbls/{*}showPercent").get("val") == "1"

    (saved,) = load_workbook(path).active._charts
    (combined,) = saved.dLbls.dLbl
    assert combined.idx == 3
    assert combined.tx.rich.p[0].r[0].t == "Travel & meals"


def test_a_combined_label_requires_a_name_and_a_pie_of_pie() -> None:
    op = {"op": "chart", "sheet": "Sheet", "at": "E2", "source": "A1:B5"}
    with pytest.raises(ValueError, match="combined_label"):
        parse_ops([{**op, "kind": "pie", "combined_label": "Travel"}])
    with pytest.raises(ValueError, match="combined_label"):
        parse_ops([{**op, "kind": "pie_of_pie", "combined_label": " "}])


def _checkboxes(path: Path) -> dict[str, str]:
    """Each checkbox's cell (from its anchor) and linked cell, read from the saved parts."""
    import re

    with zipfile.ZipFile(path) as package:
        sheet = package.read("xl/worksheets/sheet1.xml").decode()
        rels = package.read("xl/worksheets/_rels/sheet1.xml.rels").decode()
        props = {n: package.read(n).decode() for n in package.namelist() if "ctrlProps/" in n}
        types = package.read("[Content_Types].xml").decode()
    assert "<legacyDrawing" in sheet and 'Extension="vml"' in types
    targets = dict(re.findall(r'Id="(rId\d+)"[^>]*Target="\.\./(ctrlProps/[^"]+)"', rels))
    found = {}
    for rid, col, row in re.findall(
        r'<control [^>]*r:id="(rId\d+)".*?<from><xdr:col>(\d+)</xdr:col>'
        r".*?<xdr:row>(\d+)</xdr:row>",
        sheet,
    ):
        prop = props[f"xl/{targets[rid]}"]
        assert 'objectType="CheckBox"' in prop
        link = re.search(r'fmlaLink="([^"]+)"', prop)
        assert link is not None
        found[f"{chr(65 + int(col))}{int(row) + 1}"] = link.group(1)
    return found


def test_checkboxes_go_in_the_cells_with_text_and_stay_through_later_writes(tmp_path: Path):
    book = Workbook()
    sheet = book.active
    sheet.title = "Tags"
    sheet.append(["Kind", "Tag one", "Tag two"])
    sheet.append(["Basic", "New user", "Online"])
    sheet.append(["Basic", "Old user", None])
    path = tmp_path / "tags.xlsx"
    book.save(path)

    report = modify_workbook(
        path, [{"op": "checkboxes", "sheet": "Tags", "range": "B2:C3", "link": "H2"}]
    )

    assert not report["saved_as_copy"]
    assert _checkboxes(path) == {"B2": "$H$2", "C2": "$H$3", "B3": "$H$4"}
    saved = load_workbook(path)["Tags"]
    assert [saved[f"H{r}"].value for r in (2, 3, 4)] == [False, False, False]
    assert saved["B2"].alignment.indent == 2  # the text clears its box

    report = write_cells(path, [{"sheet": "Tags", "at": "E2", "rows": [["=COUNTIF(H2:H4,TRUE)"]]}])

    assert not report["saved_as_copy"] and not report["lost_if_saved_over_original"]
    assert report["formula_results"] == {"Tags!E2": 0}
    assert _checkboxes(path) == {"B2": "$H$2", "C2": "$H$3", "B3": "$H$4"}


def test_chart_and_checkbox_resolve_a_quoted_sheet_name(tmp_path: Path) -> None:
    path = _table(tmp_path / "quoted.xlsx")
    book = load_workbook(path)
    book.active.title = "Summary"
    data = book.create_sheet("O'Brien!")
    data.append(["Item", "Amount"])
    data.append(["Rent", 1500])
    book.save(path)
    modify_workbook(
        path,
        [
            {
                "op": "chart",
                "sheet": "Summary",
                "source": "'O''Brien!'!A1:B2",
                "at": "E2",
                "kind": "column",
            },
            {"op": "checkboxes", "sheet": "Summary", "range": "A2", "link": "'O''Brien!'!D2"},
        ],
    )

    assert "<v>1500</v>" in _chart_xml(path)
    assert "'O''Brien!'!$B$2" in _chart_xml(path)
    assert _checkboxes(path) == {"A2": "'O''Brien!'!$D$2"}
    assert load_workbook(path)["O'Brien!"]["D2"].value is False


def test_a_lowercase_checkbox_link_cannot_overwrite_its_caption(tmp_path: Path) -> None:
    path = _table(tmp_path / "lowercase.xlsx")
    with pytest.raises(ValueError, match="run over"):
        modify_workbook(path, [{"op": "checkboxes", "sheet": "Data", "range": "A2", "link": "a2"}])
    assert load_workbook(path)["Data"]["A2"].value == "Rent"


def test_checkboxes_need_text_to_sit_beside_and_a_link_of_their_own(tmp_path: Path):
    book = Workbook()
    book.active.title = "Tags"
    book.active["A1"] = "One"
    path = tmp_path / "tags.xlsx"
    book.save(path)

    with pytest.raises(ValueError, match="no cell with text"):
        modify_workbook(
            path, [{"op": "checkboxes", "sheet": "Tags", "range": "B1:B4", "link": "H1"}]
        )
    with pytest.raises(ValueError, match="run over"):
        modify_workbook(path, [{"op": "checkboxes", "sheet": "Tags", "range": "A1", "link": "A1"}])
    book.active["A2"] = "Two"
    book.save(path)
    with pytest.raises(ValueError, match="run over"):  # A2's link would be A2 itself
        modify_workbook(
            path, [{"op": "checkboxes", "sheet": "Tags", "range": "A1:A2", "link": "A2"}]
        )


def test_checkboxes_with_a_caption_keep_the_original_even_when_others_are_added(
    tmp_path: Path,
):
    book = Workbook()
    book.active.title = "Tags"
    book.active["A1"] = "One"
    book.create_sheet("More")["A1"] = "Two"
    path = tmp_path / "tags.xlsx"
    book.save(path)
    modify_workbook(path, [{"op": "checkboxes", "sheet": "Tags", "range": "A1", "link": "H1"}])
    with zipfile.ZipFile(path) as package:
        entries = {n: package.read(n) for n in package.namelist()}
    (vml,) = (n for n in entries if n.endswith(".vml"))
    entries[vml] = entries[vml].replace(b'left"></div>', b'left">Done</div>')
    with zipfile.ZipFile(path, "w") as package:
        for name, data in entries.items():
            package.writestr(name, data)

    report = modify_workbook(
        path, [{"op": "checkboxes", "sheet": "More", "range": "A1", "link": "H1"}]
    )

    assert report["saved_as_copy"]
    assert any("form controls" in item for item in report["lost_if_saved_over_original"])


def test_a_chart_over_numbers_written_as_text_names_them_and_changes_nothing(
    tmp_path: Path,
) -> None:
    path = tmp_path / "survey.xlsx"
    book = Workbook()
    sheet = book.active
    sheet.title = "S"
    for row in (["Option", "Count", "Share"], ["A", "00123", "28.67%"], ["B", " 1,240", "5%"]):
        sheet.append(row)
    sheet.append(["C", "n/a", "x"])
    sheet["D2"] = 7
    book.save(path)
    original = path.read_bytes()
    chart = {"op": "chart", "sheet": "S", "kind": "pie", "source": "A1:B4", "at": "F2"}

    with pytest.raises(ValueError, match=r"S!B2, S!B3: numbers written as text.*columns"):
        modify_workbook(path, [chart])
    assert path.read_bytes() == original

    modify_workbook(path, [{**chart, "kind": "bar", "source": "A1:D4", "columns": ["D"]}])
    assert load_workbook(path)["S"]["B2"].value == "00123"


def test_charts_anchored_closer_than_their_height_are_reported(tmp_path: Path) -> None:
    chart = {"op": "chart", "sheet": "Data", "kind": "column", "source": "A1:B4"}

    close = modify_workbook(
        _table(tmp_path / "close.xlsx"), [{**chart, "at": "E2"}, {**chart, "at": "E8"}]
    )
    apart = modify_workbook(
        _table(tmp_path / "apart.xlsx"),
        [{**chart, "at": "E2", "size": [16, 2]}, {**chart, "at": "E8"}],
    )

    tall = _table(tmp_path / "tall.xlsx")
    book = load_workbook(tall)
    for row in range(2, 8):
        book["Data"].row_dimensions[row].height = 60
    book.save(tall)
    spaced = modify_workbook(tall, [{**chart, "at": "E2"}, {**chart, "at": "E8"}])

    assert any("E2 and E8 overlap" in f for f in close["findings"])
    assert not any("overlap" in f for f in spaced["findings"])
    assert not any("overlap" in f for f in apart["findings"])


@pytest.mark.parametrize("label", [None, "Travel & meals"])
def test_write_cells_preserves_pie_of_pie_on_two_saves(tmp_path: Path, label: str | None) -> None:
    from xml.etree import ElementTree as ET

    path = tmp_path / "pie.xlsx"
    book = Workbook()
    for row in [("Item", "Cost"), ("Pay", 70), ("Hotel", 20), ("Meals", 10)]:
        book.active.append(row)
    book.save(path)
    op = {
        "op": "chart",
        "sheet": "Sheet",
        "kind": "pie_of_pie",
        "source": "A1:B4",
        "at": "E2",
        "split": 2,
        "labels": True,
    }
    if label:
        op["combined_label"] = label
    tools = _block_tools(tmp_path)
    tools["EditSpreadsheet"](path=path.name, ops=[op])
    for value in (71, 72):
        tools["WriteCells"](
            path=path.name,
            blocks=[{"sheet": "Sheet", "at": "B2", "rows": [[value]]}],
            overwrite=True,
        )
        assert load_workbook(path).active["B2"].value == value
        with zipfile.ZipFile(path) as archive:
            (part,) = _charts(path)
            (pie,) = ET.fromstring(archive.read(part)).findall(".//{*}ofPieChart")
        assert pie.find("{*}serLines") is not None
        assert pie.find("{*}splitPos").get("val") == "2"
        assert pie.findtext(".//{*}dLbl/{*}tx/{*}rich/{*}p/{*}r/{*}t") == label


def test_fonts_joined_pies_and_scatters_follow_the_workbook_schema(tmp_path: Path) -> None:
    rows = [["Part", "Share", "Rest"], ["A", 5, 1], ["B", 3, 2], ["C", 2, 3], ["D", 1, 4]]
    charts = [
        {"op": "chart", "sheet": "S", "kind": kind, "source": "A1:B5", "at": f"E{at}"}
        for kind, at in (("pie_of_pie", 2), ("scatter", 20))
    ]
    path = tmp_path / "book.xlsx"
    styles = {"0": {"bold": True, "italic": True, "color": "FFFFFF"}}
    write_cells(path, [{"sheet": "S", "rows": rows, "row_styles": styles}])
    modify_workbook(path, charts)
    with zipfile.ZipFile(path) as package:
        fonts = etree.fromstring(package.read("xl/styles.xml")).findall("{*}fonts/{*}font")
        drawn = [package.read(n) for n in package.namelist() if n.startswith("xl/charts/chart")]
    plots = {
        etree.QName(node).localname: [etree.QName(child).localname for child in node]
        for chart in drawn
        for node in etree.fromstring(chart).find(".//{*}plotArea")
    }

    order = ["b", "i", "sz", "color", "name", "family", "scheme"]
    for font in fonts:
        names = [etree.QName(child).localname for child in font]
        assert names == sorted(names, key=order.index)
    assert plots["ofPieChart"][0] == "ofPieType"
    assert plots["scatterChart"][0] == "scatterStyle"


@pytest.mark.parametrize("operation", ["Read", "WriteCells"])
def test_concurrent_plain_read_cannot_take_another_workbooks_warning(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, operation: str
) -> None:
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event, current_thread

    from openpyxl.reader.excel import ExcelReader
    from openpyxl.worksheet.table import Table

    from coscribe.tools import build_file_tools, build_spreadsheet_tools

    plain = _table(tmp_path / "plain.xlsx")
    # Renaming a real table heading follows the checked rebuild path.
    book = load_workbook(plain)
    book["Data"].add_table(Table(displayName="Purchases", ref="A1:B4"))
    book.save(plain)
    spark = _with_sparklines(plain)
    originals = {p: p.read_bytes() for p in (plain, spark)}
    tools = {
        t.__name__: t
        for t in build_file_tools(tmp_path, office_tools=build_spreadsheet_tools(tmp_path))
    }
    read = tools["Read"]
    assert "Sparkline Group extension" in read(path=spark.name, sheet="Data")
    owner = current_thread()
    started, inside, parsed, finished = Event(), Event(), Event(), Event()
    parse = ExcelReader.read

    def overlapping(reader: ExcelReader) -> None:
        # Both ordinary parsers must be active when openpyxl encounters the extension.
        # Complete the plain read before the first parser returns, without faking a warning.
        if reader.data_only or finished.is_set():
            parse(reader)
        elif current_thread() is owner:
            started.set()
            assert inside.wait(10)
            try:
                parse(reader)
            finally:
                parsed.set()
            assert finished.wait(10)
        else:
            inside.set()
            assert parsed.wait(10)
            parse(reader)

    def read_plain() -> str:
        assert started.wait(10)
        try:
            return read(path=plain.name, sheet="Data")
        finally:
            finished.set()

    monkeypatch.setattr(ExcelReader, "read", overlapping)
    with ThreadPoolExecutor(max_workers=1) as pool:
        other = pool.submit(read_plain)
        if operation == "Read":
            assert "Sparkline Group extension" in read(path=spark.name, sheet="Data")
        else:
            result = tools["WriteCells"](
                path=spark.name,
                blocks=[{"sheet": "Data", "at": "B1", "rows": [["Outlay"]]}],
                overwrite=True,
            )
            assert result["saved_as_copy"]
            output = tmp_path / result["path"]
            with zipfile.ZipFile(output) as z:
                sheet = etree.fromstring(z.read("xl/worksheets/sheet1.xml"))
            (group,) = sheet.findall("./{*}extLst/{*}ext/{*}sparklineGroups//{*}sparkline")
            assert (group.findtext("{*}f"), group.findtext("{*}sqref")) == ("Data!B2:B4", "C2")
            assert result["retained_in_copy"] == ["Sparkline Group extension"]
            assert result["lost_in_copy"] == result["receipt"]["collateral"] == []
            assert "Outlay" in read(path=output.name, sheet="Data")
        assert "Sparkline Group extension" not in other.result()
    assert {p: p.read_bytes() for p in originals} == originals


def test_warning_capture_restores_outer_and_unrelated_handlers(tmp_path: Path) -> None:
    import warnings
    from concurrent.futures import ThreadPoolExecutor

    from coscribe_xlsx import open_workbook

    from coscribe.tools.office.xlsx.guard import load_watching, watch_drops

    spark = _with_sparklines(_table(tmp_path / "data.xlsx"))
    broken = tmp_path / "broken.xlsx"
    broken.write_bytes(b"not a ZIP")
    with warnings.catch_warnings(record=True) as outside:
        warnings.simplefilter("always")
        handler, filters = warnings.showwarning, warnings.filters
        with watch_drops() as outer:
            with ThreadPoolExecutor(max_workers=1) as pool:
                pool.submit(open_workbook, spark, data_only=True).result()
            with pytest.raises(zipfile.BadZipFile):
                load_watching(broken)
            assert load_watching(spark)[1] == ["Sparkline Group extension"]
            assert not outer
            open_workbook(spark)
        assert outer == {"Sparkline Group extension"}
        assert warnings.showwarning is handler and warnings.filters is filters
        assert sum("Sparkline Group extension" in str(w.message) for w in outside) == 1

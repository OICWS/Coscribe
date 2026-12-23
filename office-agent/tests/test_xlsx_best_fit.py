"""A wider edited column must not clear bestFit on the worksheet's other columns."""

from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from coscribe_xlsx import Scope, snapshot
from coscribe_xlsx.columns import explicit_width_starts
from openpyxl import Workbook, load_workbook

from coscribe.tools.office.xlsx.column_layout import widen_for_values


def _template(path: Path) -> None:
    book = Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.title = "Sales"
    sheet["B2"], sheet["F2"] = "Example", "Template"
    sheet.column_dimensions["F"].width = 19.25
    sheet.column_dimensions["F"].bestFit = True
    sheet.column_dimensions["H"].width = 9
    sheet.column_dimensions["H"].hidden = True
    archive = book.create_sheet("Archive")
    archive["A1"] = "Keep this"
    archive.column_dimensions["A"].bestFit = True
    book.save(path)


def _col(path: Path, sheet: int, index: int) -> dict[str, str]:
    with ZipFile(path) as archive:
        root = ET.fromstring(archive.read(f"xl/worksheets/sheet{sheet}.xml"))
    col = next(node for node in root.findall(".//{*}col") if node.get("min") == str(index))
    return dict(col.attrib)


def test_widening_a_cell_preserves_the_other_columns_best_fit_and_dimensions(
    tmp_path: Path,
) -> None:
    source, candidate = tmp_path / "source.xlsx", tmp_path / "candidate.xlsx"
    _template(source)
    original = source.read_bytes()
    book = load_workbook(source)
    sheet = book["Sales"]
    sheet["B3"] = "Long description of a January transaction " * 3

    widen_for_values(sheet, None, [sheet["B3"]], explicit_width_starts(source, "Sales"))
    book.save(candidate)

    assert _col(source, 1, 6)["bestFit"] == "1"
    assert _col(candidate, 1, 6) == _col(source, 1, 6)
    assert _col(candidate, 1, 8) == _col(source, 1, 8)
    assert _col(candidate, 2, 1) == _col(source, 2, 1)
    assert float(_col(candidate, 1, 2)["width"]) > 8.43
    assert _col(candidate, 1, 2).get("bestFit") is None
    assert source.read_bytes() == original


def test_comparison_detects_only_an_actual_change_to_another_columns_best_fit(
    tmp_path: Path,
) -> None:
    source, candidate = tmp_path / "source.xlsx", tmp_path / "candidate.xlsx"
    _template(source)
    book = load_workbook(source)
    sheet = book["Sales"]
    sheet["B2"] = 42
    book.save(candidate)
    scope = Scope(snapshot(source), requested={("Sales", "cell", "B2")})
    clean = scope.differences(snapshot(candidate))
    assert clean.requested == ["cell Sales!B2"] and not clean.collateral

    sheet.column_dimensions["F"].bestFit = False
    book.save(candidate)
    damaged = scope.differences(snapshot(candidate))
    assert damaged.requested == ["cell Sales!B2"]
    assert damaged.collateral == ["column Sales!F"]
    assert _col(source, 1, 6)["width"] == _col(candidate, 1, 6)["width"]

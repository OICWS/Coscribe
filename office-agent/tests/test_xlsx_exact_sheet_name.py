"""WriteCells addresses worksheets by their full Excel tab names (Bug 253)."""

from pathlib import Path

import pytest
from openpyxl import Workbook, load_workbook

from coscribe.tools.office.xlsx import build_spreadsheet_tools
from coscribe.tools.office.xlsx.blocks import parse_blocks


def _book(path: Path, target: str) -> None:
    book = Workbook()
    plain = book.active
    assert plain is not None
    plain.title = "Sales"
    plain["C2"] = 555
    plain["D2"] = "=C2*2"
    book.create_sheet(target)["C2"] = 222
    book.save(path)


@pytest.mark.parametrize("target", [" Sales", "Sales "])
def test_conflict_names_the_requested_tab(tmp_path: Path, target: str) -> None:
    path = tmp_path / "sales.xlsx"
    _book(path, target)
    write = next(
        tool for tool in build_spreadsheet_tools(tmp_path) if tool.__name__ == "WriteCells"
    )
    block = {"sheet": target, "at": "C2", "rows": [[75]]}
    original = path.read_bytes()

    with pytest.raises(ValueError) as error:
        write(path=path.name, blocks=[block])
    assert f"{target}!C2=222" in str(error.value)
    assert path.read_bytes() == original


@pytest.mark.parametrize("target", [" Sales", "Sales "])
def test_write_retains_the_exact_tab_name(tmp_path: Path, target: str) -> None:
    path = tmp_path / "sales.xlsx"
    _book(path, target)
    write = next(
        tool for tool in build_spreadsheet_tools(tmp_path) if tool.__name__ == "WriteCells"
    )
    block = {"sheet": target, "at": "C2", "rows": [[75]]}
    result = write(path=path.name, blocks=[block], overwrite=True)
    assert not result["saved_as_copy"]
    assert result["receipt"]["requested"] == [f"cell {target}!C2"]
    assert result["receipt"]["collateral"] == []
    after = load_workbook(path)
    assert after.sheetnames == ["Sales", target]
    assert after[target]["C2"].value == 75
    assert after["Sales"]["C2"].value == 555
    assert after["Sales"]["D2"].value == "=C2*2"
    assert load_workbook(path, data_only=True)["Sales"]["D2"].value == 1110


@pytest.mark.parametrize("invalid", ["", "   ", "Bad/Name", " " + "x" * 31])
def test_block_rejects_invalid_full_tab_names(invalid: str) -> None:
    with pytest.raises(ValueError, match="sheet name"):
        parse_blocks([{"sheet": invalid, "rows": [[1]]}])

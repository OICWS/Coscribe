"""Publication of new and guarded workbook copies through the public tools."""

from hashlib import sha256
from pathlib import Path
from typing import Any

import pytest
from openpyxl import load_workbook

from coscribe.tools.office.xlsx import build, build_spreadsheet_tools

from .test_xlsx_blocks import _table, _with_sparklines


def _save(path: Path, tool: str) -> dict[str, Any]:
    tools = {item.__name__: item for item in build_spreadsheet_tools(path.parent)}
    if tool == "WriteCells":
        return tools[tool](
            path=path.name, blocks=[{"sheet": "Data", "at": "A5", "rows": [["Gym"]]}]
        )
    return tools[tool](path=path.name, ops=[{"op": "add_sheet", "name": "Extra"}])


@pytest.mark.parametrize("tool", ["WriteCells", "EditSpreadsheet"])
@pytest.mark.parametrize("guarded", [False, True])
def test_new_workbook_receipt_matches_the_saved_copy(
    tmp_path: Path, tool: str, guarded: bool
) -> None:
    path = tmp_path / "book.xlsx"
    if guarded:
        path = _with_sparklines(_table(path))
    original = path.read_bytes() if guarded else None
    report = _save(path, tool)
    output = tmp_path / report["path"]
    assert report["saved_as_copy"] == guarded
    receipt = report["receipt"]
    assert receipt["output_sha256"] == sha256(output.read_bytes()).hexdigest()
    assert receipt["collateral"] == []
    if original is not None:
        assert path.read_bytes() == original
        assert receipt["source_sha256"] == sha256(original).hexdigest()
        assert receipt["requested"] == (
            ["cell Data!A5"] if tool == "WriteCells" else ["sheet Extra"]
        )
    else:
        assert receipt["requested"] == ["create workbook book.xlsx"]
    book = load_workbook(output)
    if tool == "WriteCells":
        assert book["Data"]["A5"].value == "Gym"
    else:
        assert "Extra" in book.sheetnames


@pytest.mark.parametrize("race", ["new destination", "copy destination", "copy source"])
def test_creation_refuses_a_changed_input_or_an_occupied_destination(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, race: str
) -> None:
    source = tmp_path / "book.xlsx"
    target = source
    if race.startswith("copy"):
        source = _with_sparklines(_table(source))
        target = source.with_name("sparkline (coscribe).xlsx")
    other = source if race == "copy source" else target
    before = {path: path.read_bytes() for path in tmp_path.iterdir()}
    report = build._report

    def intervene(*args: Any, **kwargs: Any) -> dict[str, Any]:
        result = report(*args, **kwargs)
        other.write_bytes(b"someone else's file")
        return result

    monkeypatch.setattr(build, "_report", intervene)
    with pytest.raises(ValueError, match="revision conflict"):
        _save(source, "WriteCells")
    assert {path: path.read_bytes() for path in tmp_path.iterdir()} == {
        **before,
        other: b"someone else's file",
    }

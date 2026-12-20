"""An explicit empty string in a neighboring cell is different from a blank."""

from io import BytesIO
from pathlib import Path
from typing import Any
from zipfile import ZipFile

import pytest
from openpyxl import Workbook, load_workbook

from coscribe.tools.office.xlsx import build, build_spreadsheet_tools


def _sample(root: Path) -> Path:
    book = Workbook()
    sheet = book.active
    assert sheet is not None
    sheet["A1"] = "X"
    sheet["B1"] = "EMPTY"
    # Assigning "" directly makes openpyxl omit the inline string on save.
    buffer = BytesIO()
    book.save(buffer)
    path = root / "explicit-empty.xlsx"
    with ZipFile(buffer) as source, ZipFile(path, "w") as target:
        for entry in source.infolist():
            data = source.read(entry)
            if entry.filename == "xl/worksheets/sheet1.xml":
                assert data.count(b"<t>EMPTY</t>") == 1
                data = data.replace(b"<t>EMPTY</t>", b"<t></t>")
            target.writestr(entry, data)
    original = load_workbook(path)["Sheet"]
    assert original["A1"].value == "X"
    assert original["B1"].value == "" and original["B1"].data_type == "s"
    return path


def _write(path: Path) -> dict[str, Any]:
    write = next(t for t in build_spreadsheet_tools(path.parent) if t.__name__ == "WriteCells")
    result: dict[str, Any] = write(
        path=path.name,
        blocks=[{"sheet": "Sheet", "at": "A1", "rows": [["Y"]]}],
        overwrite=True,
    )
    return result


def test_write_keeps_explicit_empty_text(tmp_path: Path) -> None:
    path = _sample(tmp_path)
    result = _write(path)
    assert not result["saved_as_copy"]
    assert result["receipt"]["requested"] == ["cell Sheet!A1"]
    assert result["receipt"]["collateral"] == []
    saved = load_workbook(path)["Sheet"]
    assert saved["A1"].value == "Y"
    assert saved["B1"].value == "" and saved["B1"].data_type == "s"
    assert saved["C1"].value is None


@pytest.mark.parametrize("replacement", [None, "unexpected"])
def test_write_refuses_changed_neighbor(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, replacement: str | None
) -> None:
    path = _sample(tmp_path)
    original = path.read_bytes()
    save = build._save

    def corrupt(book: Any, target: Path) -> Path:
        book["Sheet"]["B1"].value = replacement
        return save(book, target)

    monkeypatch.setattr(build, "_save", corrupt)
    with pytest.raises(ValueError, match="collateral changes to cell Sheet!B1"):
        _write(path)
    assert path.read_bytes() == original

"""A default column outline must not mask real changes to worksheet layout."""

from hashlib import sha256
from io import BytesIO
from pathlib import Path
from typing import Any
from zipfile import ZipFile

import pytest
from openpyxl import Workbook, load_workbook

from coscribe.tools.office.xlsx import build, build_spreadsheet_tools

_REVIEWED = "Reviewed by Operations"


def _sample(path: Path) -> None:
    book = Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.title = "Checks"
    sheet.append(["Status", "Draft"])
    sheet.append(["Count", 17])
    book.save(path)


def _outline(path: Path, level: int) -> None:
    # openpyxl recomputes the outline on save, so set the stored attribute directly.
    with ZipFile(BytesIO(path.read_bytes())) as source, ZipFile(path, "w") as output:
        for entry in source.infolist():
            data = source.read(entry)
            if entry.filename == "xl/worksheets/sheet1.xml":
                assert b"outlineLevelCol" not in data and data.count(b"<sheetFormatPr ") == 1
                data = data.replace(
                    b"<sheetFormatPr ", f'<sheetFormatPr outlineLevelCol="{level}" '.encode()
                )
            output.writestr(entry, data)


def _write(path: Path) -> dict[str, Any]:
    tools = {tool.__name__: tool for tool in build_spreadsheet_tools(path.parent)}
    return tools["WriteCells"](
        path=path.name,
        blocks=[{"sheet": "Checks", "at": "B1", "rows": [[_REVIEWED]]}],
        overwrite=True,
    )["receipt"]


@pytest.mark.parametrize("explicit", [False, True])
def test_default_outline_allows_only_the_requested_edit(tmp_path: Path, explicit: bool) -> None:
    original = tmp_path / "outline-zero-control.xlsx"
    _sample(original)
    if explicit:
        _outline(original, 0)
    digest = sha256(original.read_bytes()).digest()
    path = tmp_path / "working.xlsx"
    path.write_bytes(original.read_bytes())
    before = load_workbook(path)["Checks"]
    assert before.sheet_format.outlineLevelCol == (0 if explicit else None)
    assert list(before.values) == [("Status", "Draft"), ("Count", 17)]

    receipt = _write(path)

    assert receipt["requested"] == ["cell Checks!B1"] and not receipt["collateral"]
    assert list(load_workbook(path)["Checks"].values) == [("Status", _REVIEWED), ("Count", 17)]
    assert sha256(original.read_bytes()).digest() == digest


@pytest.mark.parametrize("change", ["outline", "defaultRowHeight", "customHeight", "row"])
@pytest.mark.usefixtures("workbook_rebuild")
def test_layout_damage_still_blocks_write(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, change: str
) -> None:
    path = tmp_path / "outline-zero-control.xlsx"
    _sample(path)
    if change == "outline":
        _outline(path, 0)
    original = path.read_bytes()
    save = build._save

    def damage(book: Any, target: Path) -> Path:
        sheet = book["Checks"]
        if change == "row":
            sheet.row_dimensions[2].height = 28
        elif change == "defaultRowHeight":
            sheet.sheet_format.defaultRowHeight = 22
        elif change == "customHeight":
            sheet.sheet_format.customHeight = True
        stage = save(book, target)
        if change == "outline":
            _outline(stage, 2)
        return stage

    monkeypatch.setattr(build, "_save", damage)
    detail = "row Checks!2" if change == "row" else "layout Checks"
    with pytest.raises(ValueError, match=f"collateral.*{detail}"):
        _write(path)
    assert path.read_bytes() == original

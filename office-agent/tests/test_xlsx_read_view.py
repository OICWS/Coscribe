from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any
from zipfile import ZIP_STORED, ZipFile

import pytest
from coscribe_xlsx import read_sheet
from openpyxl import Workbook
from xlsxwriter import Workbook as XlsxWriter

from coscribe.runtime import current_agent
from coscribe.tools import build_file_tools, build_spreadsheet_tools
from coscribe.tools._workspace import WorkspaceScope
from coscribe.tools.office.xlsx import read_view


def _reader(root: Path, extra: tuple[Path, ...] = ()) -> Any:
    tools = build_file_tools(
        root,
        extra_readable=extra,
        office_tools=build_spreadsheet_tools(root, extra_readable=extra),
    )
    return next(tool for tool in tools if tool.__name__ == "Read")


def _records(text: str) -> list[dict[str, Any]]:
    return [json.loads(line) for line in text.splitlines() if line.startswith('{"cell":')]


def _sample(path: Path, qty: int = 7) -> None:
    with XlsxWriter(path) as book:
        sheet = book.add_worksheet("Sales")
        hidden = book.add_worksheet("Hidden")
        hidden.hide()
        hidden.write("A1", "not requested")
        dates = book.add_format({"num_format": "yyyy-mm-dd"})
        sheet.write_row("A1", ["ID", "Qty", "Total", "Text", "Date"])
        sheet.write_string("A2", "0012")
        sheet.write_number("B2", qty)
        sheet.write_formula("C2", "=B2*2", None, qty * 2)
        sheet.write_string("D2", "Lot_x0041_7")
        sheet.write_datetime("E2", datetime(2026, 12, 25), dates)
        sheet.write_formula("A3", '=IF(1,"","x")', None, "")
        sheet.write_formula("B3", "=TRUE()", None, True)
        sheet.write_formula("C3", "=1/0", None, "#DIV/0!")
        sheet.write_formula("D3", "=1+2", None, 3)
        sheet.write_formula("E3", "=E2+1", dates, 46382)
        sheet.write_string("A4", "=2+2")
        sheet.write("B4", False)
        sheet.write_formula("C4", "=42", None, 42)
        sheet.freeze_panes(1, 1)
    # One uncached formula, and a cell with an implicit coordinate.
    replacement = path.with_suffix(".tmp")
    with ZipFile(path) as src, ZipFile(replacement, "w") as dst:
        for entry in src.infolist():
            data = src.read(entry)
            if entry.filename == "xl/worksheets/sheet1.xml":
                data = data.replace(b'<c r="C4"><f>42</f><v>42</v></c>', b"<c><f>42</f></c>")
                assert b"<c><f>42</f></c>" in data
            entry.compress_type = ZIP_STORED
            dst.writestr(entry, data)
    replacement.replace(path)


def test_each_read_parses_once_and_matches_saved_cells(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "book.xlsx"
    _sample(path)
    source = path.read_bytes()
    seen: list[bool] = []
    opening = read_view.open_workbook

    def counted(*args: Any, **kwargs: Any) -> Any:
        seen.append(kwargs.get("formula_caches") is not None)
        return opening(*args, **kwargs)

    monkeypatch.setattr(read_view, "open_workbook", counted)
    read = _reader(tmp_path)
    table = read(path.name, sheet="Sales")
    assert "| 0012 | 7 | 14 | Lot_x0041_7 |" in table
    assert "frozen at B2" in table
    result = read(path.name, sheet="Sales", cell_range="A2:E5")
    assert "'Hidden': A1:A1 (hidden)" in result and "other cells" in result
    expected = read_sheet(source, "Sales", "A2:E5").cells
    records = _records(result)
    assert [r["cell"] for r in records] == [c.address for c in expected]
    for actual, want in zip(records, expected, strict=True):
        assert actual.get("formula") == want.formula
        assert actual.get("value") == want.value
        assert actual.get("cached_value") == want.cached_value
        assert actual.get("cache_status") == want.cache_status
    assert records[4]["number_format"] == "yyyy-mm-dd"
    assert "not requested" not in result
    assert "not requested" in read(path.name, sheet="Hidden")
    assert seen == [True, True, True]
    assert path.read_bytes() == source
    # Even an in-place replacement with the same stat must be read from the new bytes.
    before_stat = path.stat()
    temp = tmp_path / "replacement.xlsx"
    with ZipFile(path) as src, ZipFile(temp, "w") as dst:
        for entry in src.infolist():
            data = src.read(entry)
            if entry.filename == "xl/worksheets/sheet1.xml":
                assert b"<v>7</v>" in data
                data = data.replace(b"<v>7</v>", b"<v>8</v>")
            dst.writestr(entry, data)
    assert temp.stat().st_size == before_stat.st_size
    path.write_bytes(temp.read_bytes())
    os.utime(path, ns=(before_stat.st_atime_ns, before_stat.st_mtime_ns))
    after_stat = path.stat()
    assert (after_stat.st_size, after_stat.st_mtime_ns, after_stat.st_ino) == (
        before_stat.st_size,
        before_stat.st_mtime_ns,
        before_stat.st_ino,
    )
    assert _records(read(path.name, sheet="Sales", cell_range="B2"))[0]["value"] == 8
    assert seen == [True, True, True, True]
    assert path.read_bytes() == temp.read_bytes()


def test_blank_range_metadata_does_not_depend_on_previous_full_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "blanks.xlsx"
    with XlsxWriter(path) as book:
        sheet = book.add_worksheet("Data")
        sheet.write("A1", "anchor")
        sheet.write_blank("C2", None, book.add_format({"num_format": "0.00"}))
        sheet.write_blank("D2", None, book.add_format({"bold": True}))
        sheet.write_string("E2", "")
        sheet.write_formula("F2", '=IF(1,"","x")', None, "")
        sheet.write_formula("G2", "=42", None, 42)
        sheet.write("J2", 7)
    replacement = path.with_suffix(".tmp")
    with ZipFile(path) as src, ZipFile(replacement, "w") as dst:
        for entry in src.infolist():
            data = src.read(entry)
            if entry.filename == "xl/worksheets/sheet1.xml":
                # Explicit numeric blank, empty inline strings, empty and missing formula caches.
                # B2 has no element at all.
                data = data.replace(b'<c r="C2"', b'<c r="A2" t="n"/><c r="C2"')
                data = data.replace(b'<c r="F2">', b'<c r="F2" t="str">')
                data = data.replace(b'<c r="G2"><f>42</f><v>42</v></c>', b'<c r="G2"><f>42</f></c>')
                data = data.replace(
                    b'<c r="J2"',
                    b'<c r="H2" t="inlineStr"/>'
                    b'<c r="I2" t="inlineStr"><is><t></t></is></c><c r="J2"',
                )
                assert b'<c r="A2" t="n"/>' in data and b'<c r="B2"' not in data
                assert b'<c r="F2" t="str">' in data and b'<c r="G2"><f>42</f></c>' in data
            dst.writestr(entry, data)
    replacement.replace(path)
    original = path.read_bytes()
    calls = 0
    opening = read_view.open_workbook

    def counted(*args: Any, **kwargs: Any) -> Any:
        nonlocal calls
        calls += 1
        return opening(*args, **kwargs)

    monkeypatch.setattr(read_view, "open_workbook", counted)
    read = _reader(tmp_path)
    before = _records(read(path.name, sheet="Data", cell_range="A2:J2"))
    assert "anchor" in read(path.name, sheet="Data")
    after = _records(read(path.name, sheet="Data", cell_range="A2:J2"))
    assert before == after
    assert after == [
        {"cell": "A2", "value": None},
        {"cell": "B2", "value": None},
        {"cell": "C2", "value": None, "number_format": "0.00"},
        {"cell": "D2", "value": None, "number_format": "General"},
        {"cell": "E2", "value": "", "number_format": "General"},
        {
            "cell": "F2",
            "formula": '=IF(1,"","x")',
            "cached_value": "",
            "cache_status": "unverified",
            "number_format": "General",
        },
        {
            "cell": "G2",
            "formula": "=42",
            "cached_value": None,
            "cache_status": "missing",
            "number_format": "General",
        },
        {"cell": "H2", "value": None, "number_format": "General"},
        {"cell": "I2", "value": "", "number_format": "General"},
        {"cell": "J2", "value": 7, "number_format": "General"},
    ]
    for actual, want in zip(after, read_sheet(original, "Data", "A2:J2").cells, strict=True):
        assert actual["cell"] == want.address
        assert actual.get("formula") == want.formula
        assert actual.get("value") == want.value
        assert actual.get("cached_value") == want.cached_value
        assert actual.get("cache_status") == want.cache_status
    assert calls == 3
    assert path.read_bytes() == original


def test_large_sparse_book_lists_sheets_without_filling_the_grid(tmp_path: Path) -> None:
    path = tmp_path / "sparse.xlsx"
    book = Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.title = "Large"
    sheet["XFD1048576"] = 99
    sheet["B2"] = "shown only on request"
    book.create_sheet("Small")["A1"] = "separate data"
    book.save(path)
    original = path.read_bytes()
    read = _reader(tmp_path)
    for args in ({}, {"sheet": "Large"}):
        text = read(path.name, **args)
        assert "XFD1048576" in text and "'Small'" in text
        assert "no worksheet cell range" in text and "other cells" in text
        assert "shown only on request" not in text
        assert len(text) < 4000
    assert _records(read(path.name, sheet="Large", cell_range="XFD1048576"))[0]["value"] == 99
    assert _records(read(path.name, sheet="Large", cell_range="B2:C2")) == [
        {"cell": "B2", "number_format": "General", "value": "shown only on request"},
        {"cell": "C2", "value": None},
    ]
    for area in ("A:A", "A1:XFD1048576", "XFE1", "A0", "B2:A1"):
        with pytest.raises(ValueError):
            read(path.name, sheet="Large", cell_range=area)
    with pytest.raises(ValueError, match="Specify sheet"):
        read(path.name, cell_range="A1")
    assert path.read_bytes() == original
    (tmp_path / "notes.txt").write_text("text", encoding="utf8")
    with pytest.raises(ValueError, match="cell_range does not apply"):
        read("notes.txt", cell_range="A1")


def test_range_text_limit_refuses_instead_of_splitting_a_cell(tmp_path: Path) -> None:
    path = tmp_path / "long.xlsx"
    book = Workbook()
    sheet = book.active
    assert sheet is not None
    for j in range(1, 5):
        sheet.cell(1, j, "x" * 32767)
    book.save(path)
    read = _reader(tmp_path)
    assert "no worksheet cell range" in read(path.name)
    with pytest.raises(ValueError, match="smaller cell_range"):
        read(path.name, sheet="Sheet", cell_range="A1:D1")
    assert len(_records(read(path.name, sheet="Sheet", cell_range="A1"))[0]["value"]) == 32767


def test_registered_read_rechecks_live_scope_each_time(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root, shared, next_root = tmp_path / "workspace", tmp_path / "shared", tmp_path / "next"
    for folder in (root, shared, next_root):
        folder.mkdir()
        _sample(folder / "book.xlsx", 23 if folder == next_root else 7)
    path = shared / "book.xlsx"
    source = path.read_bytes()
    calls: list[bool] = []
    opening = read_view.open_workbook

    def counted(*args: Any, **kwargs: Any) -> Any:
        calls.append(kwargs.get("formula_caches") is not None)
        return opening(*args, **kwargs)

    monkeypatch.setattr(read_view, "open_workbook", counted)
    folders = [shared]
    with WorkspaceScope.track_extra_folders(folders):
        read = _reader(root, (shared,))
        assert "not requested" in read(str(path), sheet="Hidden")
        assert _records(read(str(path), sheet="Sales", cell_range="B2"))[0]["value"] == 7
        assert calls == [True, True]
        token = current_agent.set("another-reader")
        try:
            read(str(path), sheet="Sales")
            assert calls == [True] * 3
        finally:
            current_agent.reset(token)
        folders.clear()
        with pytest.raises(PermissionError):
            read(str(path), sheet="Sales")
        assert calls == [True] * 3
        WorkspaceScope.grant_extra_folder(folders, shared)
        assert _records(read(str(path), sheet="Sales", cell_range="B2"))[0]["value"] == 7
        assert calls == [True] * 4
        # Primary root uses the same request-local rule, and a fresh registration has its own root.
        read("book.xlsx", sheet="Sales")
        read("book.xlsx", sheet="Sales")
        across = _reader(next_root)("book.xlsx", sheet="Sales", cell_range="B2")
        assert _records(across)[0]["value"] == 23
        assert calls == [True] * 7
    assert path.read_bytes() == source


def test_registered_read_resolves_an_ordinary_symlink_before_parsing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root, shared = tmp_path / "workspace", tmp_path / "shared"
    root.mkdir()
    shared.mkdir()
    target = shared / "book.xlsx"
    _sample(target)
    alias = root / "book.xlsx"
    try:
        alias.symlink_to(target)
    except OSError:
        pytest.skip("Creating a file symlink is not available on this machine")
    calls = 0
    opening = read_view.open_workbook

    def counted(*args: Any, **kwargs: Any) -> Any:
        nonlocal calls
        calls += 1
        return opening(*args, **kwargs)

    monkeypatch.setattr(read_view, "open_workbook", counted)
    with pytest.raises(PermissionError):
        _reader(root)(alias.name, sheet="Sales")
    assert calls == 0
    read = _reader(root, (shared,))
    assert _records(read(alias.name, sheet="Sales", cell_range="B2"))[0]["value"] == 7
    assert calls == 1


def test_registered_read_keeps_macro_suffix_opening_option(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "sample.xlsx"
    _sample(source)
    # A synthetic macro-enabled package type without any code or external link.
    path = tmp_path / "sample.xlsm"
    with ZipFile(source) as src, ZipFile(path, "w") as dst:
        for entry in src.infolist():
            data = src.read(entry)
            if entry.filename == "[Content_Types].xml":
                kind = b"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"
                assert kind in data
                data = data.replace(kind, b"application/vnd.ms-excel.sheet.macroEnabled.main+xml")
            dst.writestr(entry, data)
    original = path.read_bytes()
    calls: list[bool] = []
    opening = read_view.open_workbook

    def counted(*args: Any, **kwargs: Any) -> Any:
        calls.append(kwargs.get("keep_vba", False))
        return opening(*args, **kwargs)

    monkeypatch.setattr(read_view, "open_workbook", counted)
    text = _reader(tmp_path)(path.name, sheet="Sales", cell_range="B2")
    assert _records(text)[0]["value"] == 7
    assert calls == [True]
    assert path.read_bytes() == original


def test_read_view_refreshes_after_verified_save(tmp_path: Path) -> None:
    path = tmp_path / "edited.xlsx"
    book = Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.title = "Data"
    sheet["A1"] = 7
    sheet["A2"] = "preserve me"
    book.create_sheet("Elsewhere")["C3"] = "untouched"
    book.save(path)
    tools = {
        tool.__name__: tool
        for tool in build_file_tools(tmp_path, office_tools=build_spreadsheet_tools(tmp_path))
    }
    before = tools["Read"](path.name, sheet="Data", cell_range="A1:A2")
    assert _records(before)[0]["value"] == 7
    saved = tools["WriteCells"](
        path.name, blocks=[{"sheet": "Data", "at": "A1", "rows": [[8]]}], overwrite=True
    )
    assert saved["path"] == path.name and not saved.get("saved_as_copy")
    after = tools["Read"](path.name, sheet="Data", cell_range="A1:A2")
    assert [r["value"] for r in _records(after)] == [8, "preserve me"]
    reopened = read_sheet(path.read_bytes(), "Elsewhere", "C3").cells
    assert reopened[0].value == "untouched"
    assert read_sheet(path.read_bytes(), "Data", "A1").cells[0].value == 8

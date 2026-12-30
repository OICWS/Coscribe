"""An existing empty text cell is not a blank cell."""

from io import BytesIO
from pathlib import Path
from typing import Any
from zipfile import ZipFile

import pytest
from lxml import etree
from openpyxl import Workbook, load_workbook
from openpyxl.cell.rich_text import CellRichText
from openpyxl.styles import PatternFill

from coscribe.tools.office.xlsx import build, build_spreadsheet_tools

_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_REL = "{http://schemas.openxmlformats.org/package/2006/relationships}"
_CT = "{http://schemas.openxmlformats.org/package/2006/content-types}"
_WORKSHEET = "xl/worksheets/sheet1.xml"


def _sample(path: Path, *, shared: bool = False, name: str = "Sheet") -> Path:
    book = Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.title = name
    sheet.append(["X", "EMPTY", None, " ", '=""'])
    sheet["B1"].fill = PatternFill(fill_type="solid", fgColor="EBDDFF")
    sheet["C1"].fill = PatternFill(fill_type="solid", fgColor="DBE9FF")
    for row in range(2, 5):
        sheet[f"B{row}"] = row
    buffer = BytesIO()
    book.save(buffer)
    with ZipFile(buffer) as archive:
        parts = {item: archive.read(item) for item in archive.namelist()}
    tree = etree.fromstring(parts[_WORKSHEET])
    cell = tree.find(f".//{_NS}c[@r='B1']")
    inline = cell.find(f"{_NS}is")
    if shared:
        cell.remove(inline)
        cell.set("t", "s")
        etree.SubElement(cell, _NS + "v").text = "0"
        sst = etree.Element(_NS + "sst", nsmap={None: _NS[1:-1]})
        etree.SubElement(etree.SubElement(sst, _NS + "si"), _NS + "t").text = ""
        parts["xl/sharedStrings.xml"] = etree.tostring(sst)
        rel_path = "xl/_rels/workbook.xml.rels"
        rel = etree.fromstring(parts[rel_path])
        etree.SubElement(
            rel,
            _REL + "Relationship",
            Id="rId900",
            Type=(
                "http://schemas.openxmlformats.org/officeDocument/2006/relationships/sharedStrings"
            ),
            Target="sharedStrings.xml",
        )
        parts[rel_path] = etree.tostring(rel)
        manifest = etree.fromstring(parts["[Content_Types].xml"])
        etree.SubElement(
            manifest,
            _CT + "Override",
            PartName="/xl/sharedStrings.xml",
            ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml",
        )
        parts["[Content_Types].xml"] = etree.tostring(manifest)
    else:
        inline.find(_NS + "t").text = ""
    parts[_WORKSHEET] = etree.tostring(tree, encoding="utf-8")
    with ZipFile(path, "w") as archive:
        for item, data in parts.items():
            archive.writestr(item, data)
    return path


def _tool(path: Path, tool: str, **args: Any) -> dict[str, Any]:
    functions = {t.__name__: t for t in build_spreadsheet_tools(path.parent)}
    return functions[tool](path=path.name, **args)


def _write(path: Path, at: str, value: Any, sheet: str = "Sheet") -> dict[str, Any]:
    return _tool(
        path,
        "WriteCells",
        blocks=[{"sheet": sheet, "at": at, "rows": [[value]]}],
        overwrite=True,
    )


def _read_empty_text(path: Path, sheet: str = "Sheet") -> None:
    book = load_workbook(path)
    saved = book[sheet]
    assert saved["B1"].value == "" and saved["B1"].data_type == "s"
    assert saved["B1"].fill.fgColor.rgb == "00EBDDFF"
    assert saved["C1"].value is None and saved["C1"].fill.fgColor.rgb == "00DBE9FF"
    assert saved["D1"].value == " "
    assert saved["E1"].value == '=""' and saved["E1"].data_type == "f"
    assert saved["F1"].value is None


@pytest.mark.parametrize("shared", [False, True], ids=["inline", "shared"])
def test_write_keeps_explicit_empty_text(tmp_path: Path, shared: bool) -> None:
    path = _sample(tmp_path / "existing.xlsx", shared=shared)
    original = path.read_bytes()
    _read_empty_text(path)
    result = _write(path, "A1", "Y")
    assert result["receipt"]["requested"] == ["cell Sheet!A1"]
    assert result["receipt"]["collateral"] == []
    assert not result["saved_as_copy"]
    assert path.read_bytes() != original
    _read_empty_text(path)
    assert load_workbook(path)["Sheet"]["A1"].value == "Y"


@pytest.mark.parametrize("value", ["", {"v": "", "text": True}, None, "real text"])
def test_a_requested_value_does_not_inherit_the_old_empty_text(tmp_path: Path, value: Any) -> None:
    path = _sample(tmp_path / "overwrite.xlsx")
    receipt = _write(path, "B1", value)["receipt"]
    cell = load_workbook(path)["Sheet"]["B1"]
    assert receipt["requested"] == ["cell Sheet!B1"] and not receipt["collateral"]
    assert cell.fill.fgColor.rgb == "00EBDDFF"
    if value == "real text":
        assert cell.value == "real text" and cell.data_type == "s"
    else:
        assert cell.value is None
        # openpyxl marks a cell given an empty text, and a patched cell is simply blank.
        assert cell.data_type in ("n", "n" if value is None else "inlineStr")


@pytest.mark.parametrize("replacement", [None, "unexpected"])
@pytest.mark.usefixtures("workbook_rebuild")
def test_write_refuses_changed_neighbor(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, replacement: str | None
) -> None:
    path = _sample(tmp_path / "corruption.xlsx")
    original = path.read_bytes()
    save = build._save

    def corrupt(book: Any, target: Path, **options: Any) -> Path:
        book["Sheet"]["B1"].value = replacement
        return save(book, target, **options)

    monkeypatch.setattr(build, "_save", corrupt)
    with pytest.raises(ValueError, match="collateral changes to cell Sheet!B1"):
        _write(path, "A1", "Y")
    assert path.read_bytes() == original
    assert list(tmp_path.iterdir()) == [path]


def test_rename_keeps_existing_empty_text(tmp_path: Path) -> None:
    path = _sample(tmp_path / "rename.xlsx", shared=True)
    result = _tool(
        path, "EditSpreadsheet", ops=[{"op": "rename_sheet", "sheet": "Sheet", "name": "Moved"}]
    )
    assert result["receipt"]["requested"] == ["sheet Moved", "sheet Sheet"]
    assert not result["receipt"]["collateral"]
    _read_empty_text(path, "Moved")


@pytest.mark.parametrize("existing_copy", [False, True])
@pytest.mark.usefixtures("workbook_rebuild")
def test_guarded_copy_keeps_empty_text_without_replacing_other_files(
    tmp_path: Path, existing_copy: bool
) -> None:
    from .test_xlsx_blocks import _with_sparklines

    path = _with_sparklines(_sample(tmp_path / "seed.xlsx", name="Data"))
    old_copy = tmp_path / "sparkline (coscribe).xlsx"
    if existing_copy:
        _sample(old_copy, name="Older")
    before = {item.name: item.read_bytes() for item in tmp_path.iterdir()}

    result = _write(path, "A1", "Y", "Data")
    output = tmp_path / result["path"]
    assert result["saved_as_copy"] and result["retained_in_copy"] == ["Sparkline Group extension"]
    assert output.name == ("sparkline (coscribe 2).xlsx" if existing_copy else old_copy.name)
    assert result["receipt"]["requested"] == ["cell Data!A1"]
    assert not result["receipt"]["collateral"]
    for name, old in before.items():
        assert (tmp_path / name).read_bytes() == old
    assert {item.name for item in tmp_path.iterdir()} == set(before) | {output.name}
    with pytest.warns(UserWarning, match="Sparkline Group extension"):
        _read_empty_text(output, "Data")


def test_creation_and_recalculation_keep_their_own_input_contract(tmp_path: Path) -> None:
    created = tmp_path / "new.xlsx"
    _tool(
        created,
        "WriteCells",
        blocks=[{"sheet": "Sheet", "rows": [["", None, " ", '=""']]}],
    )
    new = load_workbook(created)["Sheet"]
    assert new["A1"].value is None and new["A1"].data_type == "inlineStr"
    assert new["B1"].value is None and new["B1"].data_type == "n"
    assert new["C1"].value == " " and new["D1"].data_type == "f"
    path = _sample(tmp_path / "recalculate.xlsx")
    result = _tool(path, "RecalculateSpreadsheet")
    assert result["receipt"]["requested"] == [] and not result["receipt"]["collateral"]
    _read_empty_text(path)


def test_save_restores_the_original_in_memory_type_on_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coscribe_xlsx import snapshot

    from coscribe.tools.office.xlsx.guard import WorkbookEdit

    path = _sample(tmp_path / "save-error.xlsx")
    book = load_workbook(path)
    original = path.read_bytes()
    edit = WorkbookEdit(path, "WriteCells")
    edit.scope.before = snapshot(path, book)

    def fail(_target: str) -> None:
        assert isinstance(book["Sheet"]["B1"].value, CellRichText)
        raise OSError("test interrupted save")

    monkeypatch.setattr(book, "save", fail)
    with pytest.raises(OSError, match="test interrupted save"):
        build._save(book, path, empty_text=build._empty_text_to_keep(book, edit))
    assert type(book["Sheet"]["B1"].value) is str and book["Sheet"]["B1"].value == ""
    assert book["Sheet"]["D1"].value == " " and book["Sheet"]["E1"].data_type == "f"
    assert path.read_bytes() == original and list(tmp_path.iterdir()) == [path]

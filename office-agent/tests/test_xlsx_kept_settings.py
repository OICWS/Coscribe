"""A save names what openpyxl cannot keep. Content goes to a copy, settings are listed."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path
from typing import Any
from zipfile import ZipFile

import pytest
from openpyxl import Workbook, load_workbook
from openpyxl.cell.rich_text import CellRichText, TextBlock
from openpyxl.cell.text import InlineFont

from coscribe.runtime_lg.turn_checks import _receipt_line
from coscribe.tools.office.xlsx.build import modify_workbook, write_cells

_EDIT = [{"sheet": "Sales", "at": "B2", "rows": [[125]]}]
_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


def _workbook(path: Path, change: Any = None) -> None:
    book = Workbook()
    book.active.title = "Sales"
    book.active["B2"] = 3
    if change:
        change(book.active)
    book.save(path)


def _rewrite(path: Path, edits: dict[str, tuple[bytes, bytes]], **new: bytes) -> None:
    out = BytesIO()
    with ZipFile(path) as source, ZipFile(out, "w") as target:
        for name in source.namelist():
            data = source.read(name)
            if name in edits:
                assert edits[name][0] in data
                data = data.replace(*edits[name], 1)
            target.writestr(name, data)
        for name, data in new.items():
            target.writestr(name.replace("__", "/").replace("_dot_", "."), data)
    path.write_bytes(out.getvalue())


@pytest.mark.usefixtures("workbook_rebuild")
def test_a_lost_printer_setting_is_named_and_the_file_is_saved_in_place(tmp_path: Path) -> None:
    path = tmp_path / "sales.xlsx"
    _workbook(path)
    rels = (
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        f'<Relationship Id="p" Type="{_REL}/printerSettings" Target="/xl/printer1.bin"/>'
        "</Relationships>"
    )
    _rewrite(
        path,
        {
            "xl/worksheets/sheet1.xml": (
                b"</worksheet>",
                f'<pageSetup xmlns:r="{_REL}" r:id="p"/></worksheet>'.encode(),
            )
        },
        **{
            "xl__worksheets___rels__sheet1_dot_xml_dot_rels": rels.encode(),
            "xl__printer1_dot_bin": b"tray 2",
        },
    )
    result = write_cells(path, _EDIT, overwrite=True)
    assert result["saved_as_copy"] is False
    assert result["receipt"]["collateral"] == []
    assert result["receipt"]["not_kept"] == ["setting Sales!pageSetup"]
    assert load_workbook(path)["Sales"]["B2"].value == 125


@pytest.mark.usefixtures("workbook_rebuild")
def test_partly_bold_text_elsewhere_sends_the_edit_to_a_copy(tmp_path: Path) -> None:
    path = tmp_path / "sales.xlsx"
    bold = CellRichText("Net ", TextBlock(InlineFont(b=True), "profit"))
    _workbook(path, lambda sheet: sheet.__setitem__("A1", bold))
    original = path.read_bytes()
    result = write_cells(path, _EDIT, overwrite=True)
    assert result["lost_if_saved_over_original"] == ["rich text Sales!A1"]
    assert result["receipt"]["collateral"] == ["rich text Sales!A1"]
    assert path.read_bytes() == original
    assert load_workbook(result["path"])["Sales"]["B2"].value == 125


@pytest.mark.usefixtures("workbook_rebuild")
@pytest.mark.parametrize(
    ("bold_at", "lost"),
    [("B1", []), ("A1", ["rich text Sales!A1"]), ("D1", ["rich text Sales!D1"])],
)
def test_a_merge_may_drop_partly_bold_text_only_with_the_cells_it_empties(
    tmp_path: Path, bold_at: str, lost: list[str]
) -> None:
    path = tmp_path / "sales.xlsx"
    bold = CellRichText("Net ", TextBlock(InlineFont(b=True), "profit"))

    def fill(sheet: Any) -> None:
        sheet["A1"] = "Sales"
        sheet[bold_at] = bold

    _workbook(path, fill)
    result = modify_workbook(path, [{"op": "merge", "sheet": "Sales", "range": "A1:B1"}])
    assert result["saved_as_copy"] is bool(lost)
    assert result["lost_if_saved_over_original"] == lost
    assert [str(area) for area in load_workbook(result["path"])["Sales"].merged_cells] == ["A1:B1"]


@pytest.mark.usefixtures("workbook_rebuild")
def test_a_footer_openpyxl_cannot_read_sends_the_edit_to_a_copy(tmp_path: Path) -> None:
    path = tmp_path / "sales.xlsx"
    _workbook(path)
    footer = b"<headerFooter><oddFooter>&amp;A&amp;RPage &amp;P</oddFooter></headerFooter>"
    _rewrite(path, {"xl/worksheets/sheet1.xml": (b"</worksheet>", footer + b"</worksheet>")})
    result = write_cells(path, _EDIT, overwrite=True)
    assert result["lost_if_saved_over_original"] == ["setting Sales!headerFooter"]


@pytest.mark.parametrize("creator", ["Ana", None])
@pytest.mark.usefixtures("workbook_rebuild")
def test_the_author_stays_wherever_the_file_keeps_it(tmp_path: Path, creator: str | None) -> None:
    path = tmp_path / "sales.xlsx"
    _workbook(path, lambda sheet: setattr(sheet.parent.properties, "creator", creator))
    data = path.read_bytes()
    out = BytesIO()
    with ZipFile(BytesIO(data)) as source, ZipFile(out, "w") as target:
        for name in source.namelist():
            text = source.read(name).replace(b"docProps/core.xml", b"package/core.psmdcp")
            target.writestr(name.replace("docProps/core.xml", "package/core.psmdcp"), text)
    path.write_bytes(out.getvalue())
    result = write_cells(path, _EDIT, overwrite=True)
    assert "not_kept" not in result["receipt"]
    assert load_workbook(path).properties.creator in (creator, "openpyxl" if not creator else "")
    with ZipFile(path) as saved:
        assert (b"creator" in saved.read("docProps/core.xml")) == (creator is not None)


def test_the_note_to_the_model_names_the_settings() -> None:
    receipt = (
        '{"receipt": {"requested": ["cell A!B2"], "allowed_consequences": [], "collateral": [],'
        ' "not_kept": ["setting A!pageSetup"]}}'
    )
    assert _receipt_line(receipt, script=False) == (
        'Saved without these settings, which the user should know: ["setting A!pageSetup"].'
    )

"""The workbook copy API shares the engine, the App's grants and its publication guards."""

from __future__ import annotations

from hashlib import sha256
from io import BytesIO
from pathlib import Path
from typing import Any
from zipfile import ZipFile

import pytest
from coscribe_xlsx import (
    CellReplacement,
    EditRefused,
    edit_workbook,
    inspect_workbook,
    open_workbook,
)
from lxml import etree

from coscribe.tools.office.xlsx import SpreadsheetToolkit, edit_xlsx_copy, inspect_xlsx

from .openxml import excel

CHANGE = CellReplacement("Q1 Sales", "B2", 10, 11)


@pytest.mark.parametrize("held", ["source.xlsx", "copy.xlsx"])
def test_copy_requires_both_file_reservations(tmp_path: Path, held: str) -> None:
    from concurrent.futures import ThreadPoolExecutor

    from coscribe.tools._document_commit import ReservationBusy, reserve_files

    source = tmp_path / "source.xlsx"
    excel.sales_book(source)
    original = source.read_bytes()
    app = SpreadsheetToolkit(tmp_path)
    revision = inspect_xlsx(app, source.name).revision
    with ThreadPoolExecutor(max_workers=1) as pool, reserve_files(tmp_path / held):
        attempt = pool.submit(edit_xlsx_copy, app, source.name, "copy.xlsx", revision, [CHANGE])
        with pytest.raises(ReservationBusy):
            attempt.result(timeout=10)
    assert source.read_bytes() == original and not (tmp_path / "copy.xlsx").exists()
    result = edit_xlsx_copy(app, source.name, "copy.xlsx", revision, [CHANGE])
    assert (tmp_path / "copy.xlsx").read_bytes() == result.data
    assert source.read_bytes() == original


def test_a_full_batch_recalculates_each_row_and_the_total_once(tmp_path: Path) -> None:
    from xlsxwriter import Workbook

    source = tmp_path / "order.xlsx"
    with Workbook(str(source)) as book:
        lines = book.add_worksheet("Lines")
        for i in range(100):
            lines.write_number(i, 0, i)
            lines.write_formula(i, 1, f"=A{i + 1}*2", None, i * 2)
        book.add_worksheet("Total").write_formula("A1", "=SUM(Lines!B1:B100)", None, 9900)
    original = source.read_bytes()
    app = SpreadsheetToolkit(tmp_path)
    page = inspect_xlsx(app, source.name, "Lines", "A1:J100")
    assert len(page.cells) == 1000
    values = [
        CellReplacement("Lines", c.address, c.value, i + 1) for i, c in enumerate(page.cells[::10])
    ]
    copy = edit_xlsx_copy(app, source.name, "revised.xlsx", page.revision, values)
    assert len(copy.receipt["requested"]) == 100
    assert len(copy.receipt["allowed_consequences"]) == 101
    assert copy.receipt["collateral"] == [] and source.read_bytes() == original
    saved = open_workbook(tmp_path / "revised.xlsx", data_only=True)
    assert [c.value for c in saved["Lines"]["B"]] == list(range(2, 201, 2))
    assert saved["Total"]["A1"].value == 10100


@pytest.mark.parametrize("damage", ["missing link", "extra link", "-1", "01", "9999"])
def test_shared_text_has_one_table_and_an_unambiguous_index(tmp_path: Path, damage: str) -> None:
    source = tmp_path / "sales.xlsx"
    excel.sales_book(source)
    candidate = BytesIO()
    with ZipFile(source) as before, ZipFile(candidate, "w") as after:
        for part in before.namelist():
            data = before.read(part)
            if damage.endswith("link") and part == "xl/_rels/workbook.xml.rels":
                links = etree.fromstring(data)
                shared = next(n for n in links if n.get("Type").endswith("/sharedStrings"))
                if damage == "missing link":
                    links.remove(shared)
                else:
                    etree.SubElement(links, shared.tag, {**shared.attrib, "Id": "rIdExtra"})
                data = etree.tostring(links)
            elif not damage.endswith("link") and part == "xl/worksheets/sheet1.xml":
                sheet = etree.fromstring(data)
                sheet.find(".//{*}c[@r='A2']/{*}v").text = damage
                data = etree.tostring(sheet)
            after.writestr(part, data)
    with pytest.raises(EditRefused, match="shared string"):
        inspect_workbook(candidate.getvalue(), "Q1 Sales", "A2")


def test_input_copy_has_identical_bytes_anchors_and_receipt(tmp_path: Path) -> None:
    source = tmp_path / "sales.xlsx"
    excel.sales_book(source)
    original = source.read_bytes()
    host = SpreadsheetToolkit(tmp_path)
    page = inspect_xlsx(host, source.name, "Q1 Sales", "B2:E2")
    assert page == inspect_workbook(original, "Q1 Sales", "B2:E2")
    assert page.revision == sha256(original).hexdigest()
    edits = [
        CHANGE,
        CellReplacement("Q1 Sales", "A2", "East", "港口"),
        CellReplacement("Q1 Sales", "E2", "same", "=1+1"),
    ]
    copy = tmp_path / "copy.xlsx"
    result = edit_xlsx_copy(host, source.name, copy.name, page.revision, edits)
    assert result == edit_workbook(original, page.revision, edits)
    assert result.data == copy.read_bytes()
    assert result.revision == sha256(result.data).hexdigest()
    assert result.receipt["requested"] == [
        "cell Q1 Sales!A2",
        "cell Q1 Sales!B2",
        "cell Q1 Sales!E2",
    ]
    assert result.receipt["collateral"] == []
    assert set(result.changed_members) == {
        "xl/worksheets/sheet1.xml",
        "xl/worksheets/sheet2.xml",
        "xl/charts/chart1.xml",
    }
    book = open_workbook(copy, data_only=True)
    worksheet = book["Q1 Sales"]
    assert worksheet["B2"].value == 11 and worksheet["B2"].comment.text == "Orders only"
    assert worksheet["E2"].value == "=1+1" and worksheet["E3"].value == "same"
    assert worksheet["D2"].value == 132 and worksheet["D4"].value == 632
    assert book["Board"]["B1"].value == 634
    with ZipFile(copy) as saved, ZipFile(source) as before:
        chart = etree.fromstring(saved.read("xl/charts/chart1.xml"))
        assert [n.text for n in chart.findall(".//{*}pt/{*}v")] == [
            "Revenue",
            "港口",
            "西区",
            "132",
            "500",
        ]
        assert before.namelist() == saved.namelist()
        for part in set(before.namelist()) - set(result.changed_members):
            assert before.read(part) == saved.read(part)
    assert source.read_bytes() == original


def test_refusals_keep_the_original_and_respect_host_grants(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coscribe.tools.office.xlsx import toolkit

    root = tmp_path / "work"
    root.mkdir()
    source = tmp_path / "read" / "sales.xlsx"
    source.parent.mkdir()
    excel.sales_book(source)
    original = source.read_bytes()
    host = SpreadsheetToolkit(root, extra_readable=[source.parent])
    revision = inspect_xlsx(host, str(source)).revision
    with pytest.raises(PermissionError):
        inspect_xlsx(SpreadsheetToolkit(root), str(source))
    with pytest.raises(PermissionError):
        edit_xlsx_copy(host, str(source), str(source.with_name("other.xlsx")), revision, [CHANGE])
    for ops, reason in [
        ([CHANGE, CHANGE], "Duplicate"),
        ([CellReplacement("Q1 Sales", "D2", 120, 123)], "Formula"),
    ]:
        with pytest.raises(EditRefused, match=reason):
            edit_xlsx_copy(host, str(source), "copy.xlsx", revision, ops)
    with pytest.raises(EditRefused, match="changed"):
        edit_xlsx_copy(host, str(source), "copy.xlsx", "0" * 64, [CHANGE])
    assert source.read_bytes() == original and not list(root.glob("*.xlsx"))
    edit_xlsx_copy(host, str(source), "first.xlsx", revision, [CHANGE])
    first = (root / "first.xlsx").read_bytes()
    with pytest.raises(FileExistsError):
        edit_xlsx_copy(host, str(source), "first.xlsx", revision, [CHANGE])
    assert (root / "first.xlsx").read_bytes() == first and source.read_bytes() == original
    publish = toolkit.publish_copy

    def competing_editor(*args: Any) -> None:
        source.write_bytes(b"another editor")
        publish(*args)

    monkeypatch.setattr(toolkit, "publish_copy", competing_editor)
    with pytest.raises(ValueError, match="changed"):
        edit_xlsx_copy(host, str(source), "later.xlsx", revision, [CHANGE])
    assert not (root / "later.xlsx").exists() and source.read_bytes() == b"another editor"

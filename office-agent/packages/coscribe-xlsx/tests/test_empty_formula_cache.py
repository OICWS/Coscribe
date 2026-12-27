"""Empty-string formula results are stored values, not verified or missing results."""

from io import BytesIO
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import pytest
from coscribe_xlsx import SheetReadError, read_sheet
from openpyxl import Workbook


def _workbook(target: str | None = None, *, external: bool = False) -> bytes:
    book = Workbook()
    sheet = book.create_sheet("Sales")
    for address in ("B2", "C2", "D2", "E2", "F2", "G2", "H2"):
        sheet[address] = '=IF(TRUE,"","no")'
    sheet["A2"] = 0
    book.active["B2"] = "unrelated"
    book.active["A1"].hyperlink = "https://example.invalid/ordinary-external-link"
    original = BytesIO()
    book.save(original)
    out = BytesIO()
    with ZipFile(original) as before, ZipFile(out, "w") as after:
        for info in before.infolist():
            content = before.read(info)
            if target and info.filename == "xl/_rels/workbook.xml.rels":
                root = ET.fromstring(content)
                sheet_rel = root.find(".//{*}Relationship[@Target='/xl/worksheets/sheet2.xml']")
                assert sheet_rel is not None
                sheet_rel.set("Target", target)
                if external:
                    sheet_rel.set("TargetMode", "External")
                content = ET.tostring(root, encoding="utf-8")
            if info.filename == "xl/worksheets/sheet2.xml":
                root = ET.fromstring(content)
                for address, kind, value in [
                    ("B2", "str", ""),
                    ("C2", "str", None),
                    ("D2", "str", " "),
                    ("E2", "str", "complete"),
                    ("F2", "b", "0"),
                    ("G2", "e", "#N/A"),
                    ("H2", "n", ""),
                ]:
                    c = root.find(f".//{{*}}c[@r='{address}']")
                    assert c is not None
                    c.set("t", kind)
                    v = c.find("{*}v")
                    assert v is not None
                    if value is None:
                        c.remove(v)
                    else:
                        v.text = value
                content = ET.tostring(root, encoding="utf-8")
            after.writestr(info, content)
    return out.getvalue()


def test_explicit_empty_text_cache_is_distinct_from_absent_or_nontext_cache() -> None:
    data = _workbook()
    cells = read_sheet(data, "Sales", "A2:I2").cells
    assert [(c.address, c.cached_value, c.cache_status) for c in cells] == [
        ("A2", None, None),
        ("B2", "", "unverified"),
        ("C2", None, "missing"),
        ("D2", " ", "unverified"),
        ("E2", "complete", "unverified"),
        ("F2", False, "unverified"),
        ("G2", "#N/A", "unverified"),
        ("H2", None, "missing"),
        ("I2", None, None),
    ]
    assert cells[0].value == 0 and cells[1].formula == '=IF(TRUE,"","no")'
    assert read_sheet(data, "Sheet", "B2").cells[0].value == "unrelated"


def test_empty_cache_in_an_implicitly_addressed_cell_on_the_selected_sheet() -> None:
    data = _workbook()
    changed = BytesIO()
    with ZipFile(BytesIO(data)) as original, ZipFile(changed, "w") as out:
        for info in original.infolist():
            content = original.read(info)
            if info.filename == "xl/worksheets/sheet2.xml":
                root = ET.fromstring(content)
                cell = root.find(".//{*}c[@r='B2']")
                assert cell is not None
                del cell.attrib["r"]  # Follows explicit A2 by one column.
                content = ET.tostring(root, encoding="utf-8")
            out.writestr(info, content)
    result = read_sheet(changed.getvalue(), "Sales", "B2").cells[0]
    assert (result.address, result.cached_value, result.cache_status) == ("B2", "", "unverified")


@pytest.mark.parametrize("target", ["./worksheets/sheet2.xml", "parts/../worksheets/sheet2.xml"])
def test_cache_inspection_follows_the_selected_worksheets_resolved_part(target: str) -> None:
    data = _workbook(target)
    assert read_sheet(data).sheets == ["Sheet", "Sales"]
    assert read_sheet(data, "Sheet", "B2").cells[0].value == "unrelated"
    empty, missing = read_sheet(data, "Sales", "B2:C2").cells
    assert (empty.cached_value, empty.cache_status) == ("", "unverified")
    assert (missing.cached_value, missing.cache_status) == (None, "missing")


@pytest.mark.parametrize(
    ("target", "external"), [("urn:example:external-sheet", True), ("missing-sheet.xml", False)]
)
def test_cache_inspection_does_not_read_an_unavailable_sheet(target: str, external: bool) -> None:
    data = _workbook(target, external=external)
    assert read_sheet(data).sheets == ["Sheet"]
    with pytest.raises(SheetReadError, match="Choose a worksheet"):
        read_sheet(data, "Sales", "B2")
    assert read_sheet(data, "Sheet", "B2").cells[0].value == "unrelated"


def _renamed_workbook(parent: str) -> bytes:
    """Retarget the package root, content types and the workbook's own relationships."""
    from posixpath import normpath, relpath

    new_book = f"{parent}/ledger.xml"
    changed = BytesIO()
    with ZipFile(BytesIO(_workbook())) as before, ZipFile(changed, "w") as after:
        for info in before.infolist():
            name = info.filename
            content = before.read(info)
            if name in {"[Content_Types].xml", "_rels/.rels"}:
                content = content.replace(b"xl/workbook.xml", new_book.encode())
            elif name == "xl/workbook.xml":
                name = new_book
            elif name == "xl/_rels/workbook.xml.rels":
                name = f"{parent}/_rels/ledger.xml.rels"
                root = ET.fromstring(content)
                for rel in root:
                    target = rel.attrib["Target"]
                    part = target[1:] if target.startswith("/") else normpath(f"xl/{target}")
                    rel.set("Target", relpath(part, parent))
                content = ET.tostring(root, encoding="utf-8")
            after.writestr(name, content)
    return changed.getvalue()


@pytest.mark.parametrize("parent", ["xl", "reports"])
def test_empty_cache_in_a_nonstandard_workbook_part(parent: str) -> None:
    data = _renamed_workbook(parent)
    assert read_sheet(data).sheets == ["Sheet", "Sales"]
    assert read_sheet(data, "Sheet", "B2").cells[0].value == "unrelated"
    for address, expected in [("B2", ("", "unverified")), ("C2", (None, "missing"))]:
        (cell,) = read_sheet(data, "Sales", address).cells
        assert (cell.cached_value, cell.cache_status) == expected

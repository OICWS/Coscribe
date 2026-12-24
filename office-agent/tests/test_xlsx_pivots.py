"""Native PivotTable membership and one-time refresh controls for #1549."""

from pathlib import Path
from typing import Any
from zipfile import ZipFile

import pytest
from coscribe_xlsx import Scope, snapshot
from lxml import etree
from openpyxl import Workbook, load_workbook
from openpyxl.pivot import cache, record, table

from coscribe.tools.office.xlsx import build_spreadsheet_tools
from coscribe.tools.office.xlsx.blocks import Block, Cell
from coscribe.tools.office.xlsx.build import _save, link_pivot_records, write_cells
from coscribe.tools.office.xlsx.calc import recalculate
from coscribe.tools.office.xlsx.guard import WorkbookEdit

ROWS = [
    ("SO-101", "North", "Approved", 100),
    ("SO-102", "North", "Approved", 80),
    ("SO-103", "South", "Approved", 60),
    ("SO-104", "North", "Projected", 900),
    ("SO-105", "South", "Projected", 200),
]
FIELDS = ["Order", "Region", "Status", "Amount"]


def _source(book: Any, title: str, rows: list[tuple[str, str, str, int]]) -> Any:
    data = book.create_sheet(title)
    data.append(FIELDS)
    for row in rows:
        data.append(row)
    src = cache.WorksheetSource(ref=data.dimensions, sheet=title)
    fields = []
    records = []
    for i, name in enumerate(FIELDS):
        if i in (1, 2):
            members = ["North", "South"] if i == 1 else ["Approved", "Projected"]
            items = cache.SharedItems(_fields=[record.Text(v=label) for label in members])
        else:
            items = None
        fields.append(cache.CacheField(name=name, sharedItems=items))
    c = cache.CacheDefinition(
        id="rId1",
        cacheSource=cache.CacheSource(type="worksheet", worksheetSource=src),
        cacheFields=fields,
        recordCount=len(rows),
    )
    for key, region, status, amount in rows:
        records.append(
            record.Record(
                _fields=[
                    record.Text(v=key),
                    record.Index(v=int(region == "South")),
                    record.Index(v=int(status == "Projected")),
                    record.Number(v=amount),
                ]
            )
        )
    c.records = record.RecordList(r=records)
    return c


def _report(book: Any, name: str, src: Any, cid: int, filtered: bool = False) -> None:
    sheet = book.create_sheet(name)
    sheet["A1"] = "Status"
    sheet["B1"] = "Approved" if filtered else "All"
    sheet["A3"] = "Region"
    sheet["B3"] = "Sum of Amount"
    sheet["A4"], sheet["A5"], sheet["A6"] = "North", "South", "Grand Total"
    north, south = (180, 60) if filtered else (1080, 260)
    if name == "Prior":
        north, south = 200, 120
    sheet["B4"], sheet["B5"], sheet["B6"] = north, south, north + south
    pivot = table.TableDefinition(
        name="ApprovedByRegion" if filtered else name,
        cacheId=cid,
        dataCaption="Values",
        location=table.Location(ref="A3:B6", firstHeaderRow=1, firstDataRow=1, firstDataCol=1),
        pivotFields=[
            table.PivotField(),
            table.PivotField(axis="axisRow", items=[table.FieldItem(x=0), table.FieldItem(x=1)]),
            table.PivotField(
                axis="axisPage",
                multipleItemSelectionAllowed=True,
                items=[table.FieldItem(x=0), table.FieldItem(x=1, h=True if filtered else None)],
            ),
            table.PivotField(dataField=True),
        ],
        pageFields=[table.PageField(fld=2)],
        rowFields=[table.RowColField(x=1)],
        rowItems=[table.RowColItem(x=[record.Index(v=i)]) for i in [0, 1]]
        + [table.RowColItem(t="grand")],
        dataFields=[table.DataField(name="Sum of Amount", fld=3)],
    )
    pivot.cache = src
    sheet.add_pivot(pivot)


def _sales(path: Path, multiple: bool = True, on_load: bool | None = None) -> None:
    book = Workbook()
    checks = book.active
    checks.title = "Checks"
    checks["B1"] = "Do not edit"
    book.calculation.fullCalcOnLoad = on_load
    shared = _source(book, "Orders", ROWS)
    shared.refreshOnLoad = on_load
    _report(book, "Dashboard", shared, 1, True)
    if multiple:
        _report(book, "All", shared, 1)
        prior = _source(
            book,
            "PriorOrders",
            [("P-101", "North", "Approved", 200), ("P-102", "South", "Approved", 120)],
        )
        _report(book, "Prior", prior, 2)
    else:
        checks["B2"] = "=SUM(Orders!D2:D6)"
        checks["B3"] = "=Dashboard!B6"
    link_pivot_records(book)
    book.save(path)


_REVIEWED = "Reviewed by Operations"
_REPORT = "xl/pivotTables/pivotTable1.xml"
_CACHE = "xl/pivotCache/pivotCacheDefinition1.xml"
_RECORDS = "xl/pivotCache/pivotCacheRecords1.xml"
_BOOK = "xl/workbook.xml"


def _split(parts: dict[str, bytes]) -> None:
    # The clone has the same source, cache fields, records and visible totals.
    for name in [_CACHE, _RECORDS, "xl/pivotCache/_rels/pivotCacheDefinition1.xml.rels"]:
        parts[name.replace("1.xml", "3.xml")] = parts[name].replace(
            b"Records1.xml", b"Records3.xml"
        )
    rels = "xl/pivotTables/_rels/pivotTable2.xml.rels"
    parts[rels] = parts[rels].replace(b"Definition1.xml", b"Definition3.xml")
    report = "xl/pivotTables/pivotTable2.xml"
    parts[report] = parts[report].replace(b'cacheId="1"', b'cacheId="3"')
    for part, query, attr in [
        (_BOOK, ".//{*}pivotCache", "cacheId"),
        ("xl/_rels/workbook.xml.rels", "{*}Relationship", "Target"),
        ("[Content_Types].xml", "{*}Override", "PartName"),
    ]:
        root = etree.fromstring(parts[part])
        for node in root.findall(query):
            if node.get(attr) not in {"1", "/" + _CACHE, "/" + _RECORDS}:
                continue
            clone = etree.fromstring(etree.tostring(node))
            clone.set(attr, node.get(attr).replace("1", "3"))
            for key in clone.attrib:
                if key == "Id" or key.endswith("}id"):
                    clone.set(key, "rIdClone")
            node.getparent().append(clone)
        parts[part] = etree.tostring(root)


def _candidate(path: Path, change: str) -> Path:
    with ZipFile(path) as archive:
        parts = {n: archive.read(n) for n in archive.namelist()}
    checks = "xl/worksheets/sheet1.xml"
    parts[checks] = parts[checks].replace(b"Do not edit", _REVIEWED.encode())
    if change == "remove":
        parts[_REPORT] = parts[_REPORT].replace(b' h="1"', b"")
    if change in ("remap", "reindex"):
        parts[_CACHE] = parts[_CACHE].replace(
            b'<s v="Approved"/><s v="Projected"/>', b'<s v="Projected"/><s v="Approved"/>'
        )
        records = etree.fromstring(parts[_RECORDS])
        for row in records:
            row[2].set("v", str(1 - int(row[2].get("v"))))
        parts[_RECORDS] = etree.tostring(records)
        if change == "reindex":
            for report in (_REPORT, "xl/pivotTables/pivotTable2.xml"):
                root = etree.fromstring(parts[report])
                for item in root.find("{*}pivotFields")[2].find("{*}items"):
                    item.set("x", str(1 - int(item.get("x"))))
                parts[report] = etree.tostring(root)
    if change == "renumber":
        for name in parts:
            if name == _BOOK or name.startswith("xl/pivotTables/pivotTable"):
                parts[name] = (
                    parts[name]
                    .replace(b'cacheId="1"', b'cacheId="9"')
                    .replace(b'cacheId="2"', b'cacheId="1"')
                )
    if change == "alias":
        root = etree.fromstring(parts[_BOOK])
        caches = root.find("{*}pivotCaches")
        alias = etree.fromstring(etree.tostring(caches[0]))
        alias.set("cacheId", "3")
        caches.append(alias)
        parts[_BOOK] = etree.tostring(root)
        report = "xl/pivotTables/pivotTable2.xml"
        parts[report] = parts[report].replace(b'cacheId="1"', b'cacheId="3"')
    if change == "split":
        _split(parts)
    if change == "refreshOnLoad":
        parts[_CACHE] = parts[_CACHE].replace(
            b"<pivotCacheDefinition ", b'<pivotCacheDefinition refreshOnLoad="1" '
        )
    if change == "fullCalcOnLoad":
        parts[_BOOK] = parts[_BOOK].replace(b"<calcPr ", b'<calcPr fullCalcOnLoad="1" ')
    if change == "omit_full_calc":
        parts[_BOOK] = parts[_BOOK].replace(b' fullCalcOnLoad="0"', b"")
    stage = path.with_name("candidate.xlsx")
    with ZipFile(stage, "w") as archive:
        for name, data in parts.items():
            archive.writestr(name, data)
    return stage


@pytest.mark.parametrize(
    "change",
    [
        "clean",
        "reindex",
        "renumber",
        "alias",
        "remove",
        "remap",
        "split",
        "refreshOnLoad",
        "fullCalcOnLoad",
        "omit_full_calc",
    ],
)
def test_verify_pivot_state_on_an_unrelated_edit(tmp_path: Path, change: str) -> None:
    path = tmp_path / "sales.xlsx"
    _sales(path, on_load=False if change == "omit_full_calc" else None)
    original = path.read_bytes()
    edit = WorkbookEdit(path, "WriteCells")
    edit.scope.before = snapshot(path, load_workbook(path))
    edit.scope.cells([Block("Checks", 1, 2, [[Cell(_REVIEWED)]])])
    stage = _candidate(path, change)
    result = recalculate(stage)
    assert result["status"] == "success"
    saved = load_workbook(stage)
    assert saved["Dashboard"]["B6"].value == 240
    assert saved["All"]["B6"].value == 1340
    assert saved["Prior"]["B6"].value == 320
    if change in ("clean", "renumber", "reindex", "alias"):
        edit.verify(stage, saved, result)
        assert edit.changes == {
            "requested": ["cell Checks!B1"],
            "allowed_consequences": [],
            "collateral": [],
        }
    else:
        reason = {
            "remove": "pivot filter",
            "remap": "pivot filter",
            "split": "pivot cache",
            "omit_full_calc": "fullCalcOnLoad",
        }.get(change, change)
        with pytest.raises(ValueError, match=f"collateral.*{reason}"):
            edit.verify(stage, saved, result)
    assert path.read_bytes() == original


def test_kept_rows_change_only_with_the_source_they_copy(tmp_path: Path) -> None:
    path = tmp_path / "sales.xlsx"
    _sales(path, multiple=False)

    def report(
        cells: list[tuple[str, int, int, Any]], kept: Any, width: int | None = None, rows: int = 0
    ) -> list[str]:
        book = load_workbook(path)
        scope = Scope(snapshot(path, load_workbook(path)))
        for sheet, row, col, value in cells:
            book[sheet].cell(row, col).value = value
            scope.requested.add((sheet, "cell", book[sheet].cell(row, col).coordinate))
        book["Dashboard"]._pivots[0].cache.records.r[1]._fields[3].v = kept
        for row in book["Dashboard"]._pivots[0].cache.records.r if width else ():
            row._fields = (row._fields * 2)[:width]
        if rows:
            cache = book["Dashboard"]._pivots[0].cache
            cache.cacheSource.worksheetSource.ref = f"A1:D{rows + 1}"
            cache.records.r = cache.records.r[:rows]
        after = snapshot(_save(book, path))
        return [key for key in scope.differences(after).collateral if key.startswith("pivot data")]

    source = ("Orders", 3, 4, 130)
    assert report([source], 130) == []
    # The new rows have to say what the source says, and the source has to be the target.
    assert len(report([source], 131)) == 1
    assert len(report([("Dashboard", 1, 9, 5)], 130)) == 1
    # A report adds up a number but not a text that looks like one.
    assert len(report([("Orders", 3, 4, "130")], 130)) == 1
    # The report may not start to read fewer rows.
    assert len(report([source], 130, rows=2)) == 1
    # A row that lost a value or gained one is not the source row.
    assert len(report([source], 130, width=3)) == 1
    assert len(report([source], 130, width=5)) == 1


def test_one_time_refresh_keeps_the_saved_totals_without_on_load_flags(tmp_path: Path) -> None:
    path = tmp_path / "sales.xlsx"
    _sales(path, multiple=False)
    original = path.read_bytes()
    edit = WorkbookEdit(path, "WriteCells")
    book = load_workbook(path)
    edit.scope.before = snapshot(path, book)
    # The script supplies the refreshed cache and dependent totals. Recalculating
    # worksheet formulas alone cannot refresh a native PivotTable.
    changes = [("Orders", 3, 4, 130), ("Dashboard", 4, 2, 230), ("Dashboard", 6, 2, 290)]
    for sheet, row, col, value in changes:
        book[sheet].cell(row, col).value = value
        edit.scope.cells([Block(sheet, row, col, [[Cell(value)]])])
    book["Dashboard"]._pivots[0].cache.records.r[1]._fields[3].v = 130
    stage = _save(book, path)
    result = recalculate(stage)
    edit.verify(stage, load_workbook(stage), result)
    with ZipFile(stage) as archive:
        assert etree.fromstring(archive.read(_CACHE)).get("refreshOnLoad") is None
        assert etree.fromstring(archive.read(_BOOK)).find("{*}calcPr").get("fullCalcOnLoad") is None
        assert etree.fromstring(archive.read(_RECORDS))[1][3].get("v") == "130"
    final = load_workbook(stage, data_only=True)
    assert [final["Checks"][a].value for a in ("B2", "B3")] == [1390, 290]
    assert final["Dashboard"]._pivots[0].pivotFields[2].items[1].h
    assert path.read_bytes() == original


@pytest.mark.parametrize("rename", [True, False])
def test_shared_reports_follow_sheet_operations_and_keep_on_load_settings(
    tmp_path: Path, rename: bool
) -> None:
    path = tmp_path / "sales.xlsx"
    _sales(path, on_load=rename)
    tools = {t.__name__: t for t in build_spreadsheet_tools(tmp_path)}
    op = (
        {"op": "rename_sheet", "sheet": "All", "name": "All orders"}
        if rename
        else {"op": "delete_sheet", "sheet": "All"}
    )
    receipt = tools["EditSpreadsheet"](path=path.name, ops=[op])["receipt"]
    assert receipt["collateral"] == []
    book = load_workbook(path)
    assert ("All orders" in book.sheetnames) == rename
    assert "All" not in book.sheetnames
    assert book.calculation.fullCalcOnLoad is rename
    assert book["Dashboard"]._pivots[0].cache.refreshOnLoad is rename


def test_each_pivot_cache_keeps_its_own_rows_through_a_save(tmp_path: Path) -> None:
    path = tmp_path / "sales.xlsx"
    _sales(path)
    rows = snapshot(path)["Prior", "pivot data", "Prior"]
    result = write_cells(path, [{"sheet": "Checks", "at": "B1", "rows": [["Seen"]]}], None, True)
    assert result["saved_as_copy"] is False
    saved = snapshot(path)
    assert saved["Prior", "pivot data", "Prior"] == rows
    assert saved["Dashboard", "pivot data", "ApprovedByRegion"] != rows


def test_the_rows_of_a_report_cannot_be_deleted_but_can_be_renamed(tmp_path: Path) -> None:
    path = tmp_path / "sales.xlsx"
    _sales(path)
    original = path.read_bytes()
    edit = {t.__name__: t for t in build_spreadsheet_tools(tmp_path)}["EditSpreadsheet"]
    with pytest.raises(ValueError, match="pivot"):
        edit(path=path.name, ops=[{"op": "delete_sheet", "sheet": "PriorOrders"}])
    assert path.read_bytes() == original
    edit(path=path.name, ops=[{"op": "rename_sheet", "sheet": "PriorOrders", "name": "Last year"}])
    book = load_workbook(path)
    source = book["Prior"]._pivots[0].cache.cacheSource.worksheetSource
    assert source.sheet == "Last year"

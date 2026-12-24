"""A structure operation takes every reference to what it changes along, or refuses before it
writes and names what stands in the way (batch 45 R3)."""

import re
from contextlib import nullcontext
from pathlib import Path
from typing import Any
from zipfile import ZipFile

import pytest
from openpyxl import Workbook, load_workbook
from openpyxl.chart import BarChart, Reference
from openpyxl.formatting.rule import FormulaRule
from openpyxl.workbook.defined_name import DefinedName
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.worksheet.table import Table

from coscribe.tools.office.xlsx import build_spreadsheet_tools
from coscribe.tools.office.xlsx.sheet_names import rename, renamed, vml_formulas
from coscribe.tools.office.xlsx.text_addresses import addresses, tables_in


def _formula(cell: str, text: str) -> Any:
    def add(book: Any) -> None:
        book["Summary"][cell] = text

    return add


def _name(book: Any) -> None:
    book.defined_names["Budget"] = DefinedName("Budget", attr_text="Sales!$B$2")


def _local_name(book: Any) -> None:
    name = DefinedName("Local", attr_text="Sales!$B$3")
    book["Summary"].defined_names["Local"] = name


def _chart(book: Any) -> None:
    chart = BarChart()
    chart.add_data(Reference(book["Sales"], min_col=2, min_row=1, max_row=3), titles_from_data=True)
    chart.set_categories(Reference(book["Sales"], min_col=1, min_row=2, max_row=3))
    book["Summary"].add_chart(chart, "H2")


def _validation(book: Any) -> None:
    rule = DataValidation(type="list", formula1="Sales!$A$2:$A$3")
    rule.add("F1")
    book["Summary"].add_data_validation(rule)


def _rule(book: Any) -> None:
    book["Summary"].conditional_formatting.add("F1", FormulaRule(formula=["Sales!$B$2>1"]))


def _link(book: Any) -> None:
    from openpyxl.worksheet.hyperlink import Hyperlink

    book["Summary"]["F3"] = "go"
    book["Summary"]["F3"].hyperlink = Hyperlink(ref="F3", location="Sales!A1")


def _column_formula(book: Any) -> None:
    from openpyxl.worksheet.table import TableFormula

    sheet = book["Summary"]
    for row in (["Key", "Value"], ["k", "=Sales!B2"]):
        sheet.append(row)
    table = Table(displayName="Keys", ref=f"A{sheet.max_row - 1}:B{sheet.max_row}")
    sheet.add_table(table)
    table._initialise_columns()
    for column, name in zip(table.tableColumns, ("Key", "Value"), strict=True):
        column.name = name
    table.tableColumns[1].calculatedColumnFormula = TableFormula(attr_text="Sales!B2")


# Each way a workbook can name a sheet, with the words a refusal uses for it.
USERS: dict[str, tuple[Any, str]] = {
    "formula": (_formula("B1", "=Sales!B2*2"), "Summary!B1"),
    "quoted": (_formula("B3", "=SUM('Sales'!B2:B3)"), "Summary!B3"),
    "text": (_formula("B5", '=INDIRECT("Sales!B2")'), "Summary!B5"),
    "text link": (_formula("B6", '=HYPERLINK("#Sales!A1","go")'), "Summary!B6"),
    "name": (_name, "name Budget"),
    "local name": (_local_name, "name Local"),
    "chart": (_chart, "chart Summary!H2"),
    "validation": (_validation, "rule or sparkline on Summary"),
    "rule": (_rule, "rule or sparkline on Summary"),
    "link": (_link, "link Summary!F3"),
    "column formula": (_column_formula, "table on Summary"),
}
BOX = {"op": "checkboxes", "sheet": "Summary", "range": "J1", "empty_cells": True}


def _book(folder: Path, *users: str) -> Path:
    path = folder / "book.xlsx"
    book = Workbook()
    sales = book.active
    sales.title = "Sales"
    for row in (["Item", "Amount"], ["a", 47], ["b", 5]):
        sales.append(row)
    archive = book.create_sheet("Archive")
    for row in (["Item", "Amount"], ["old", 88], ["older", 9]):
        archive.append(row)
    book.create_sheet("Summary")["A1"] = "Sales!A1 is only a text"
    for user in users:
        USERS[user][0](book)
    sales.print_area = "A1:B3"
    book.save(path)
    tools = {tool.__name__: tool for tool in build_spreadsheet_tools(folder)}
    tools["RecalculateSpreadsheet"](path=path.name)
    return path


def _edit(path: Path, *ops: dict[str, Any]) -> dict[str, Any]:
    tools = {tool.__name__: tool for tool in build_spreadsheet_tools(path.parent)}
    result: dict[str, Any] = tools["EditSpreadsheet"](path=path.name, ops=list(ops))
    return result


def _cells(path: Path, *blocks: dict[str, Any]) -> dict[str, Any]:
    tools = {tool.__name__: tool for tool in build_spreadsheet_tools(path.parent)}
    result: dict[str, Any] = tools["WriteCells"](
        path=path.name, blocks=list(blocks), overwrite=True
    )
    return result


def _xml(path: Path) -> str:
    with ZipFile(path) as package:
        return "\n".join(
            package.read(name).decode()
            for name in package.namelist()
            if name.startswith("xl/") and name.endswith((".xml", ".vml", ".rels"))
        )


def _part(path: Path, name: str) -> str:
    with ZipFile(path) as package:
        return package.read(name).decode()


def _rename(old: str, new: str) -> dict[str, str]:
    return {"op": "rename_sheet", "sheet": old, "name": new}


def _values(path: Path) -> dict[str, Any]:
    sheet = load_workbook(path, data_only=True)["Summary"]
    return {cell.coordinate: cell.value for row in sheet.iter_rows() for cell in row}


@pytest.mark.parametrize("name", ["Revenue", "Q1 revenue", "R&D's", "SALES", "A1", "收入"])
def test_a_rename_reaches_every_reference(tmp_path: Path, name: str) -> None:
    path = _book(tmp_path, *USERS)
    _edit(path, {**BOX, "link": "Sales!E1"})
    values = _values(path)
    chart = _part(path, "xl/charts/chart1.xml")
    result = _edit(path, _rename("Sales", name))
    assert result["receipt"]["collateral"] == [] and not result["saved_as_copy"]
    assert result["receipt"]["requested"] == sorted([f"sheet {name}", "sheet Sales"])
    assert load_workbook(path).sheetnames == [name, "Archive", "Summary"]
    assert _values(path) == values
    left = re.findall(r"(?<![\w])'?Sales'?!", _xml(path))
    assert left == ["Sales!"]  # the text in Summary!A1
    if name == "Revenue":
        assert _part(path, "xl/charts/chart1.xml").replace("Revenue", "Sales") == chart
    # A later change of the cell still reaches the formula.
    _cells(path, {"sheet": name, "at": "B2", "rows": [[100]]})
    assert _values(path)["B1"] == 200


@pytest.mark.parametrize(
    "link",
    [
        "<x:FmlaLink>{}!A1</x:FmlaLink>",
        "<FmlaLink>{}!A1</FmlaLink>",
        '<e:FmlaLink xmlns:e="urn:schemas-microsoft-com:office:excel">{}!A1</e:FmlaLink>',
        '<e-v:FmlaLink xmlns:e-v="urn:schemas-microsoft-com:office:excel">{}!A1</e-v:FmlaLink>',
        "<e-v:FmlaLink>{}!A1</e-v:FmlaLink><br>",  # No correct XML.
    ],
)
def test_a_control_link_follows_in_each_spelling_of_its_element(tmp_path: Path, link: str) -> None:
    with ZipFile(_book(tmp_path)) as package:
        entries = {name: package.read(name) for name in package.namelist()}
    part = "xl/drawings/vmlDrawing1.vml"
    entries[part] = f"<xml>{link.format('Sales')}</xml>".encode()
    rename(entries, {"Sales": "Revenue"})
    assert entries[part].decode() == f"<xml>{link.format('Revenue')}</xml>"


@pytest.mark.parametrize("text", ["<![CDATA[Sales!A1]]>", "Sal<!-- -->es!A1", "&#83;ales!A1"])
def test_a_control_link_follows_however_its_text_is_written(tmp_path: Path, text: str) -> None:
    with ZipFile(_book(tmp_path)) as package:
        entries = {name: package.read(name) for name in package.namelist()}
    part = "xl/drawings/vmlDrawing1.vml"
    head = '<?xml version="1.0" encoding="UTF-16"?>'
    entries[part] = f"{head}<xml><FmlaLink>{text}</FmlaLink></xml>".encode("utf-16")
    rename(entries, {"Sales": "Revenue"})
    assert vml_formulas(entries[part]) == ["Revenue!A1"]


@pytest.mark.parametrize("name", ["---", "\U0001f4b0"])
def test_a_sheet_named_with_signs_only_changes_beside_a_picture(tmp_path: Path, name: str) -> None:
    from openpyxl.drawing.image import Image
    from PIL import Image as Picture

    path = _book(tmp_path)
    book = load_workbook(path)
    Picture.new("RGB", (4, 4), "red").save(tmp_path / "red.png")
    book["Summary"].add_image(Image(tmp_path / "red.png"), "F2")
    book["Archive"].title = name
    book.save(path)
    original = path.read_bytes()
    _edit(path, _rename(name, "Old"))
    assert load_workbook(path).sheetnames == ["Sales", "Old", "Summary"]
    path.write_bytes(original)
    _edit(path, {"op": "delete_sheet", "sheet": name})
    assert load_workbook(path).sheetnames == ["Sales", "Summary"]


def test_sheets_that_trade_names_take_their_references_along(tmp_path: Path) -> None:
    """Bug 293: a formula, a name and a chart moved to the sheet that took the old name."""
    path = _book(tmp_path, "formula", "name", "chart")
    ops = [_rename("Sales", "Spare"), _rename("Archive", "Sales"), _rename("Spare", "Archive")]
    result = _edit(path, *ops)
    assert result["receipt"]["requested"] == ["sheet Archive", "sheet Sales"]
    book = load_workbook(path)
    assert book.sheetnames == ["Archive", "Sales", "Summary"]
    assert book["Summary"]["B1"].value == "=Archive!B2*2" and _values(path)["B1"] == 94
    assert book.defined_names["Budget"].attr_text == "Archive!$B$2"
    assert set(re.findall(r"<(?:c:)?f>'?(\w+)", _part(path, "xl/charts/chart1.xml"))) == {"Archive"}


@pytest.mark.parametrize("user", USERS)
def test_a_sheet_that_is_used_is_not_deleted(tmp_path: Path, user: str) -> None:
    path = _book(tmp_path, user)
    original = path.read_bytes()
    # The second operation gave the reference a new meaning before.
    for ops in (
        [{"op": "delete_sheet", "sheet": "Sales"}],
        [{"op": "delete_sheet", "sheet": "Sales"}, _rename("Archive", "Sales")],
    ):
        with pytest.raises(ValueError, match=f"'Sales'.*{re.escape(USERS[user][1])}"):
            _edit(path, *ops)
        assert path.read_bytes() == original


@pytest.mark.parametrize("place", ["name", "formula", "quoted"])
def test_a_sheet_inside_a_range_of_sheets_is_not_deleted(tmp_path: Path, place: str) -> None:
    path = _book(tmp_path)
    book = load_workbook(path)
    if place == "quoted":
        book["Sales"].title, book["Summary"].title = "Q 1", "Q 3"
    total = "SUM('Q 1:Q 3'!B2)" if place == "quoted" else "SUM(Sales:Summary!B2)"
    if place == "formula":
        book["Summary"]["D9"] = f"={total}"
    else:
        book.defined_names["Total"] = DefinedName("Total", attr_text=total)
    book.save(path)
    original = path.read_bytes()
    user = "Summary!D9" if place == "formula" else "name Total"
    with pytest.raises(ValueError, match=f"'Archive'.*{user}"):
        _edit(path, {"op": "delete_sheet", "sheet": "Archive"})
    assert path.read_bytes() == original


def test_a_sheet_outside_a_range_of_sheets_can_be_deleted(tmp_path: Path) -> None:
    path = _book(tmp_path)
    book = load_workbook(path)
    book.defined_names["Total"] = DefinedName("Total", attr_text="SUM(Archive:Summary!B2)")
    book.save(path)
    _edit(path, {"op": "delete_sheet", "sheet": "Sales"})
    assert load_workbook(path).defined_names["Total"].attr_text == "SUM(Archive:Summary!B2)"


def test_a_check_box_that_uses_the_sheet_stops_its_deletion(tmp_path: Path) -> None:
    path = _book(tmp_path)
    _edit(path, {**BOX, "link": "Sales!E1"})
    original = path.read_bytes()
    with pytest.raises(ValueError, match="Summary.*Sales"):
        _edit(path, {"op": "delete_sheet", "sheet": "Sales"})
    assert path.read_bytes() == original


def test_an_unused_sheet_can_be_deleted_and_its_name_used_again(tmp_path: Path) -> None:
    path = _book(tmp_path, "formula")
    result = _edit(path, {"op": "delete_sheet", "sheet": "Archive"}, _rename("Sales", "Archive"))
    assert "sheet Archive" in result["receipt"]["requested"]
    assert load_workbook(path).sheetnames == ["Archive", "Summary"]
    assert _values(path)["B1"] == 94


def test_sheets_that_use_each_other_can_go_together(tmp_path: Path) -> None:
    path = _book(tmp_path, "formula")
    _edit(path, *({"op": "delete_sheet", "sheet": name} for name in ("Sales", "Summary")))
    assert load_workbook(path).sheetnames == ["Archive"]


@pytest.mark.parametrize("space", ["", " "])
def test_a_name_built_from_a_cell_stops_a_rename(tmp_path: Path, space: str) -> None:
    path = _book(tmp_path)
    _cells(
        path, {"sheet": "Summary", "at": "B1", "rows": [["Sales", f'=INDIRECT{space}(B1&"!B2")']]}
    )
    original = path.read_bytes()
    with pytest.raises(ValueError, match=r"Summary!C1.*INDIRECT"):
        _edit(path, _rename("Sales", "Revenue"))
    assert path.read_bytes() == original


# None of these is one text or one cell. Whether each can lead to the sheet or table is not asked.
BUILT = [
    '"Sales"&"!B2"',
    'LOWER("Sales!B2")',
    '("Sales!B2")',
    'IF(TRUE,SUBSTITUTE(Summary!$A$1,"x","y"),"Archive!A1")',
    "ADDRESS(ROW()+1,2)",
    '"B"&Summary!$A$1',
    "Summary!$A$1&Summary!$B$1",
    "Summary!$A$1:$A$2",
    "+Summary!$A$1",
    'INDIRECT("Summary!$A$1")',
    "Stored",
    "Summary!Stored",
    "A1048577",
    "Keys[Value]",
    "'[Other.xlsx]Summary'!$A$1",
    '{"Sales!B2"}',
    '"Archive!A1"&""',
    "TRUE",
]


def _far(path: Path, place: str, formula: str, stored: str = '"Archive!A1"') -> bytes:
    book = load_workbook(path)
    for name in ("Stored", "A1048577"):
        book.defined_names[name] = DefinedName(name, attr_text=stored)
    if place == "name":
        book.defined_names["Far"] = DefinedName("Far", attr_text=formula)
    elif place == "cell":
        book["Summary"]["G7"] = "=" + formula
    else:
        rule = DataValidation(type="list", formula1=formula)
        rule.add("C5")
        book["Summary"].add_data_validation(rule)
    book.save(path)
    return path.read_bytes()


@pytest.mark.parametrize("argument", BUILT)
@pytest.mark.parametrize("place", ["name", "list", "cell"])
def test_an_address_that_a_formula_builds_stops_a_change_of_a_sheet(
    tmp_path: Path, place: str, argument: str
) -> None:
    path = _book(tmp_path)
    original = _far(path, place, f"SUM(INDIRECT ({argument},TRUE))")
    for op in (_rename("Sales", "Revenue"), {"op": "delete_sheet", "sheet": "Sales"}):
        with pytest.raises(ValueError, match="(name Far|on Summary|Summary!G7): .*INDIRECT"):
            _edit(path, op)
        assert path.read_bytes() == original
    if place != "cell":  # Excel reads a name in any case.
        _edit(path, _rename("Sales", "SALES"))


@pytest.mark.parametrize("link", ["HYPERLINK(Stored)", 'HYPERLINK("#"&Stored,"go")'])
@pytest.mark.parametrize("place", ["name", "cell"])
def test_a_link_that_a_formula_builds_stops_a_change_of_a_sheet(
    tmp_path: Path, place: str, link: str
) -> None:
    path = _book(tmp_path)
    original = _far(path, place, link)
    for op in (_rename("Sales", "Revenue"), {"op": "delete_sheet", "sheet": "Sales"}):
        with pytest.raises(ValueError, match="(name Far|Summary!G7): .*HYPERLINK"):
            _edit(path, op)
    assert path.read_bytes() == original


@pytest.mark.parametrize(
    "link",
    [
        '"https://example.com/"&Summary!A1',
        'CONCATENATE("mailto:",Summary!A1,"#Sales!A1")',
        '"Sales!report.xlsx"',
        "Summary!$A$1",
    ],
)
def test_a_link_out_of_the_workbook_does_not_stop_a_rename(tmp_path: Path, link: str) -> None:
    path = _book(tmp_path)  # Summary!A1 is `Sales!A1 is only a text`, without `#`.
    _far(path, "name", f'HYPERLINK({link},"go")')
    _edit(path, _rename("Sales", "Revenue"))
    assert load_workbook(path).defined_names["Far"].attr_text == f'HYPERLINK({link},"go")'


@pytest.mark.parametrize(
    ("argument", "text", "stops"),
    [
        ("Summary!$A$1", "Sales!B2", True),
        ("Summary!$A$1", "'sales'!B2", True),
        ("Summary!$A$1", "Sales!A:A", True),
        ("Summary!$A$1", "Sales!A1:'Sales'!B2", True),
        ("Summary!$A$1", "Sales!R2C2", True),
        ("Summary!$A$1", '="Archive!B"&2', True),  # A formula builds it in the cell.
        ("Summary!$A$1", "Archive!B2", False),
        ("Summary!$A$1", "Regions", False),
        ("Summary!$H$9", "Sales!B2", False),
        ("Sales!$H$9", "Sales!B2", False),
        ("Gone!$A$1", "Archive!B2", True),
    ],
)
@pytest.mark.parametrize("place", ["name", "list"])
def test_an_address_in_one_cell_is_read(
    tmp_path: Path, place: str, argument: str, text: str, stops: bool
) -> None:
    path = _book(tmp_path)
    book = load_workbook(path)
    book["Summary"]["A1"] = text
    book.save(path)
    original = _far(path, place, f"INDIRECT({argument})")
    with pytest.raises(ValueError) if stops else nullcontext():
        _edit(path, _rename("Sales", "Revenue"))
    assert (path.read_bytes() == original) == stops


@pytest.mark.parametrize(
    ("area", "argument", "stops"),
    [
        ("C5:C7", "A1", True),  # C7 reads A3.
        ("C5:C6", "A1", False),
        ("C5 C7", "A1", True),
        ("C5:C7", "A$1", False),
        ("C5:D5", "A3", True),
    ],
)
def test_a_cell_that_moves_with_a_rule_is_read_at_each_place(
    tmp_path: Path, area: str, argument: str, stops: bool
) -> None:
    path = _book(tmp_path)
    book = load_workbook(path)
    book["Summary"]["A1"], book["Summary"]["A3"] = "Archive!B2", "Sales!B2"
    rule = DataValidation(type="list", formula1=f"INDIRECT({argument})", sqref=area)
    book["Summary"].add_data_validation(rule)
    book.defined_names["Far"] = DefinedName("Far", attr_text="INDIRECT(Archive!$A$1)")
    book.save(path)
    if stops:
        with pytest.raises(ValueError, match="on Summary: .*Summary!A3, which holds 'Sales!B2'"):
            _edit(path, _rename("Sales", "Revenue"))
        _cells(path, {"sheet": "Summary", "at": "A3", "rows": [["Archive!B3"]]})
    _edit(path, _rename("Sales", "Revenue"))
    book = load_workbook(path)
    book.defined_names["Far"].attr_text = "INDIRECT(Archive!A1)"
    book.save(path)
    with pytest.raises(ValueError, match="name Far: .*Put [$] before"):
        _edit(path, _rename("Revenue", "Sales"))


@pytest.mark.parametrize(
    ("text", "stops"),
    [
        ("[book.xlsx]Sales!A1", True),
        ("#'[book.xlsx]Sales'!A1", True),
        ("[book.xlsx]Archive!A1", True),
        ("[book.xlsx]Plan!A1", True),
        ("book.xlsx!Plan1[Actual]", True),
        ("'book.xlsx'!Plan1", True),
        ("book.xlsx!Other1", True),
        ("'C:\\\\Reports\\\\[book.xlsx]Sales'!A1", True),
        ("https://example.com/files/[book.xlsx]Sales!A1", True),
        ("Archive!A1", False),
    ],
)
@pytest.mark.parametrize("form", ['INDIRECT("{}")', 'HYPERLINK("{}")', "INDIRECT(Summary!$A$1)"])
def test_an_address_with_the_name_of_the_file_stops_a_change(
    tmp_path: Path, form: str, text: str, stops: bool
) -> None:
    """Excel takes the name of the open workbook too."""
    path = _plan(tmp_path)
    book = load_workbook(path)
    book["Summary"]["A1"] = text
    del book.defined_names["Spent"]
    book.save(path)
    original = _far(path, "name", form.format(text))
    with pytest.raises(ValueError, match="name Far: ") if stops else nullcontext():
        _edit(path, _rename("Sales", "Revenue"), {"op": "delete_sheet", "sheet": "Plan"})
    assert (path.read_bytes() == original) == stops


def test_a_link_to_a_file_stops_where_it_names_the_sheet(tmp_path: Path) -> None:
    path = _book(tmp_path)
    book = load_workbook(path)
    book["Summary"]["A1"] = "C:\\Reports\\book.xlsx#Sales!A1"
    book.save(path)
    for link in ('"book.xlsx#Sales!A1"', "Summary!$A$1", '"C:\\Reports\\"&Summary!$A$2'):
        _far(path, "name", f"HYPERLINK({link})")
        with pytest.raises(ValueError, match="name Far: .*HYPERLINK"):
            _edit(path, _rename("Sales", "Revenue"))
    _far(path, "name", 'HYPERLINK("other.xlsx#Prices!A1")')
    _edit(path, _rename("Sales", "Revenue"))


@pytest.mark.parametrize(
    ("ref", "cell", "text", "stops"),
    [
        ("H1:H2", "$H$2", "Archive!B2", True),
        ("H1:H2", "$H$2", None, True),  # The file need not hold the results.
        ("H1", "$H$2", None, True),  # A result that spills can grow.
        ("H1", "$H$2", "Archive!B2", False),  # This text is in its way.
        ("H2:H3", "$H$1", None, False),
        ("H1:H2", "$G$2", None, False),
    ],
)
@pytest.mark.parametrize("change", ["sheet", "heading"])
def test_a_result_of_an_array_formula_is_not_known(
    tmp_path: Path, change: str, ref: str, cell: str, text: str | None, stops: bool
) -> None:
    from openpyxl.worksheet.formula import ArrayFormula

    path = _plan(tmp_path)
    book = load_workbook(path)
    first = ref.partition(":")[0]
    book["Summary"][first] = ArrayFormula(ref, '="Archive!B"&ROW(A1:A2)')
    if text:
        book["Summary"][cell.replace("$", "")] = text
    book.save(path)
    original = _far(path, "name", f"INDIRECT(Summary!{cell})")
    with pytest.raises(ValueError, match="name Far: .*formula") if stops else nullcontext():
        if change == "sheet":
            _edit(path, _rename("Sales", "Revenue"))
        else:
            _cells(path, SWAP)
    assert (path.read_bytes() == original) == stops


@pytest.mark.parametrize("kind", ["location", "target"])
def test_a_link_to_a_table_keeps_the_sheet_of_the_table(tmp_path: Path, kind: str) -> None:
    from openpyxl.worksheet.hyperlink import Hyperlink

    path = _plan(tmp_path)
    book = load_workbook(path)
    del book.defined_names["Spent"]
    place = {"location": "Plan1"} if kind == "location" else {"target": "#Plan1"}
    book["Summary"]["F5"].hyperlink = Hyperlink(ref="F5", **place)
    book.save(path)
    with pytest.raises(ValueError, match="still uses .*'Plan'.*Plan1"):
        _edit(path, {"op": "delete_sheet", "sheet": "Plan"})


@pytest.mark.parametrize("name", ["archive", "", "a/b", "x" * 32, "'a"])
def test_a_rename_refuses_a_name_that_excel_does_not_take(tmp_path: Path, name: str) -> None:
    path = _book(tmp_path)
    for op in (_rename("Sales", name), {"op": "add_sheet", "name": name}):
        with pytest.raises(ValueError, match="sheet"):
            _edit(path, op)
    if name == "archive":
        with pytest.raises(ValueError, match="'Archive'"):
            _cells(path, {"sheet": name, "at": "A1", "rows": [["x"]]})


@pytest.mark.parametrize("existing", [False, True])
def test_check_boxes_stay_on_their_sheet_in_the_order_given(tmp_path: Path, existing: bool) -> None:
    """Bug 317: they went to the sheet that had the name at the end, over what it held."""
    path = _book(tmp_path)
    box = {**BOX, "sheet": "Sales", "range": "D2", "link": "Archive!F2", "checked": True}
    moves = [_rename("Sales", "Done"), _rename("Archive", "Sales"), _rename("Summary", "Archive")]
    _cells(path, *({"sheet": s, "at": "F2", "rows": [["note"]]} for s in ("Sales", "Summary")))
    if existing:
        _edit(path, box)
        _edit(path, *moves)
    else:
        _edit(path, box, *moves)
    book = load_workbook(path)
    assert book.sheetnames == ["Done", "Sales", "Archive"]
    assert [book[name]["F2"].value for name in book.sheetnames] == ["note", True, "note"]
    links = re.findall(r'fmlaLink="([^"]*)"', _xml(path))
    assert [link.replace("'", "") for link in links] == ["Sales!$F$2"]
    assert "<control " in _part(path, "xl/worksheets/sheet1.xml")


@pytest.mark.parametrize(
    ("formula", "expected"),
    [
        ("[1]Sales!A1+'[1]Sales'!A1", "[1]Sales!A1+'[1]Sales'!A1"),
        ("SUM([1]Sales:Jan!A1,Sales!A1)", "SUM([1]Sales:Jan!A1,'New one'!A1)"),
        ("SUM([1]Jan:Sales!A1)", "SUM([1]Jan:Sales!A1)"),
        ("SUM('[1]Jan:Sales'!A1)", "SUM('[1]Jan:Sales'!A1)"),
        ("SUM('C:\\a\\[b.xlsx]Sales:Q 1'!A1)", "SUM('C:\\a\\[b.xlsx]Sales:Q 1'!A1)"),
        ('IF(A1="Sales!A1",Sales!A1)', "IF(A1=\"Sales!A1\",'New one'!A1)"),
        ("T[It''s]+Sales!A1", "T[It''s]+'New one'!A1"),
        ("Sales!#REF!+#REF!A1", "'New one'!#REF!+#REF!A1"),
        ("XSales!A1-Sales2!A1", "XSales!A1-Sales2!A1"),
        ("SUM(Sales!A1:Sales!B2)", "SUM('New one'!A1:'New one'!B2)"),
        ("SUM(Sales!A2:Sales!B2)", "SUM('New one'!A2:'New one'!B2)"),
        ("SUM(Sales!$A$2:Sales!B2)", "SUM('New one'!$A$2:'New one'!B2)"),
        ("SUM(Sales!Jan:Sales!Feb)", "SUM('New one'!Jan:'New one'!Feb)"),
        ("SUM('A2:Sales'!A1)", "SUM('A2:New one'!A1)"),
        ('HYPERLINK("#Sales!A1","Sales!A1")', 'HYPERLINK("#\'New one\'!A1","Sales!A1")'),
        ('HYPERLINK("Sales!report.xlsx","go")', 'HYPERLINK("Sales!report.xlsx","go")'),
        (
            'HYPERLINK(IF(A1,"#","Sales!report.xlsx"),"go")',
            'HYPERLINK(IF(A1,"#","Sales!report.xlsx"),"go")',
        ),
        ('HYPERLINK("#Old"&"Sales!A1","go")', 'HYPERLINK("#Old"&"Sales!A1","go")'),
        ('IF("Sales!A1"=B1,INDIRECT("Sales!A1"))', 'IF("Sales!A1"=B1,INDIRECT("\'New one\'!A1"))'),
        ("SUM('Jan:Sales'!A1)", "SUM('Jan:New one'!A1)"),
        ("SUM(Jan:Sales!A1)", "SUM('Jan:New one'!A1)"),
        ("T[[#This Row],[a]]*sales!Total", "T[[#This Row],[a]]*'New one'!Total"),
    ],
)
def test_only_a_reference_to_the_sheet_gets_the_new_name(formula: str, expected: str) -> None:
    names = {"sales": "New one", "jan": "Jan", "sales2": "Sales2", "xsales": "XSales", "a2": "A2"}
    assert renamed(formula, names) == expected


def test_a_formula_in_a_table_follows_a_column_it_names_without_the_table() -> None:
    from openpyxl.worksheet.table import TableFormula

    from coscribe.tools.office.xlsx.table_headings import follow_headings

    sheet = (book := Workbook()).active
    for row in (
        ["Actual", "Budget", "Total"],
        [1, 2, "=IF([@Actual]>0,'Ann''s'!A1,\"[Actual]\")+[1]Actual!A1"],
    ):
        sheet.append(row)
    sheet["E2"] = "=[1]Actual!A1+[Actual]"
    table = Table(displayName="Plan", ref="A1:C2")
    sheet.add_table(table)
    table._initialise_columns()
    for column, cell in zip(table.tableColumns, sheet[1], strict=False):
        column.name = cell.value
    table.tableColumns[2].calculatedColumnFormula = TableFormula(attr_text="[@[Actual]]*2")
    sheet["A1"], sheet["B1"] = "Budget", "Actual"
    follow_headings(book, {sheet.title: ["A1", "B1"]})
    assert sheet["C2"].value == "=IF([@Budget]>0,'Ann''s'!A1,\"[Actual]\")+[1]Actual!A1"
    assert table.tableColumns[2].calculatedColumnFormula.attr_text == "[@[Budget]]*2"
    assert sheet["E2"].value == "=[1]Actual!A1+[Actual]"


def test_an_error_code_in_a_csv_file_stays_text(tmp_path: Path) -> None:
    """Bug 152."""
    path = _book(tmp_path)
    (tmp_path / "codes.csv").write_text("#N/A,#ref!,ok,7\n")
    _cells(path, {"sheet": "Archive", "at": "D1", "from_csv": "codes.csv"})
    sheet = load_workbook(path)["Archive"]
    assert [sheet[c].data_type for c in ("D1", "E1", "F1", "G1")] == ["s", "s", "s", "n"]


@pytest.mark.parametrize("number", [9223372036854775807, -9223372036854775807, 10**400])
def test_a_number_excel_cannot_hold_is_refused(tmp_path: Path, number: int) -> None:
    """Bug 179."""
    path = _book(tmp_path)
    original = path.read_bytes()
    with pytest.raises(ValueError, match="15 digits.*text"):
        _cells(path, {"sheet": "Archive", "at": "D1", "rows": [[number]]})
    assert path.read_bytes() == original
    _cells(path, {"sheet": "Archive", "at": "D1", "rows": [[10**16, 123456789012345]]})
    assert load_workbook(path)["Archive"]["D1"].value == 10**16


@pytest.mark.parametrize("number", [12345678901234568, -12345678901234568, 0.1 + 0.2])
@pytest.mark.parametrize("new_file", [False, True])
def test_a_written_number_keeps_its_digits_in_a_rebuild(
    tmp_path: Path, number: float, new_file: bool
) -> None:
    """Bug 179: a note rebuilds the workbook, which wrote 16 digits."""
    path = tmp_path / "new.xlsx" if new_file else _book(tmp_path)
    cells = [[{"v": number, "note": "office number"}], [number], [f"=D1={number!r}"]]
    _cells(path, {"sheet": "Archive", "at": "D1", "rows": cells})
    _edit(path, {"op": "add_sheet", "name": "Later"})
    sheet = load_workbook(path)["Archive"]
    assert [sheet["D1"].value, sheet["D2"].value] == [number, number]
    assert sheet["D1"].comment.text == "office number"
    assert load_workbook(path, data_only=True)["Archive"]["D3"].value is True


@pytest.mark.parametrize("number", [12345678901234568, -12345678901234568])
def test_a_number_nobody_named_keeps_its_digits(tmp_path: Path, number: int) -> None:
    """Bug 179: the note of another cell, or an operation, rounded it too."""
    path = _book(tmp_path)
    _cells(path, {"sheet": "Archive", "at": "D1", "rows": [[number]]})
    _cells(path, {"sheet": "Archive", "at": "A9", "rows": [[{"v": "x", "note": "why"}]]})
    _edit(path, {"op": "cols", "sheet": "Archive", "cols": "A", "width": 30})
    assert load_workbook(path)["Archive"]["D1"].value == number


def test_a_choice_with_a_comma_is_refused_and_a_quote_is_kept(tmp_path: Path) -> None:
    """Bug 245."""
    path = _book(tmp_path)
    original = path.read_bytes()
    op = {"op": "validation", "sheet": "Archive", "range": "D1:D3"}
    with pytest.raises(ValueError, match="'ACME, Inc.'.*source"):
        _edit(path, {**op, "list": ["ACME, Inc.", "Other"]})
    assert path.read_bytes() == original
    _edit(path, {**op, "list": ['6" pipe', "Other"]})
    (rule,) = load_workbook(path)["Archive"].data_validations.dataValidation
    assert rule.formula1 == '"6"" pipe,Other"'


def test_fit_to_width_keeps_the_other_page_settings(tmp_path: Path) -> None:
    """Bug 261."""
    from openpyxl.worksheet.properties import PageSetupProperties

    path = _book(tmp_path)
    book = load_workbook(path)
    book["Archive"].sheet_properties.pageSetUpPr = PageSetupProperties(autoPageBreaks=False)
    book.save(path)
    _edit(path, {"op": "print", "sheet": "Archive", "fit_width": 1})
    page = load_workbook(path)["Archive"].sheet_properties.pageSetUpPr
    assert (page.autoPageBreaks, page.fitToPage) == (False, True)


@pytest.mark.parametrize("cells", [["B2", "C3"], ["B2", "B2"], ["B2", "A2", "C1", "D4", None]])
def test_frozen_panes_can_be_set_again(tmp_path: Path, cells: list[str | None]) -> None:
    """Bug 284: Excel repairs a sheet with more than four selections."""
    path = _book(tmp_path)
    for at in cells:
        _edit(path, {"op": "freeze", "sheet": "Archive", **({"at": at} if at else {})})
        view = load_workbook(path)["Archive"].sheet_view
        panes = [selection.pane for selection in view.selection]
        assert len(panes) == len(set(panes)) <= 4
        assert load_workbook(path)["Archive"].freeze_panes == at


def test_a_name_is_replaced_whatever_its_letter_case(tmp_path: Path) -> None:
    """Bug 287."""
    path = _book(tmp_path, "name")
    result = _edit(path, {"op": "name", "name": "BUDGET", "ref": "Sales!$B$3"})
    assert result["receipt"]["collateral"] == []
    names = load_workbook(path).defined_names
    assert {name: names[name].attr_text for name in names} == {"BUDGET": "Sales!$B$3"}


def test_merged_cells_do_not_overlap(tmp_path: Path) -> None:
    """Bug 295."""
    path = _book(tmp_path)
    op = {"op": "merge", "sheet": "Archive"}
    _edit(path, {**op, "range": "A5:C5"})
    original = path.read_bytes()
    for area in ("C5:E5", "B4:B6", "A5:D6"):
        with pytest.raises(ValueError, match="overlaps the merged cells A5:C5"):
            _edit(path, {**op, "range": area})
        assert path.read_bytes() == original
    _edit(path, {**op, "range": "D5:F5"}, {**op, "range": "A5:C5"})
    _edit(path, {**op, "range": "A5:C5", "undo": True}, {**op, "range": "A5:B6"})
    assert {str(r) for r in load_workbook(path)["Archive"].merged_cells.ranges} == {
        "D5:F5",
        "A5:B6",
    }


@pytest.mark.parametrize("cell", ["K1", "L2", "M1"])
def test_a_note_beside_the_link_cells_is_not_written_over(tmp_path: Path, cell: str) -> None:
    """Bug 298: only the first helper column was checked before a list was made again."""
    path = _book(tmp_path)
    _cells(
        path,
        {"sheet": "Archive", "at": "K9", "rows": [["n", "n", "n"]]},
    )
    op = {"op": "checkboxes", "sheet": "Archive", "range": "A2:A3", "link": "J1", "list": "H1"}
    _edit(path, op)
    _edit(path, op)
    _cells(path, {"sheet": "Archive", "at": cell, "rows": [["Reviewed by Finance"]]})
    original = path.read_bytes()
    with pytest.raises(ValueError, match=f"would write over {cell}"):
        _edit(path, op)
    assert path.read_bytes() == original


@pytest.mark.parametrize("column", ["B", "C", "D", "B:D", "A:C", "F"])
@pytest.mark.parametrize("change", [{"width": 29}, {"hidden": True}])
def test_one_column_of_a_group_can_change(
    tmp_path: Path, column: str, change: dict[str, Any]
) -> None:
    """Bug 325: the group kept its old setting for the column too."""
    path = _book(tmp_path)
    book = load_workbook(path)
    group = book["Archive"].column_dimensions["B"]
    group.min, group.max, group.width = 2, 4, 18
    book.save(path)
    assert '<col width="18" customWidth="1" min="2" max="4"' in _part(
        path, "xl/worksheets/sheet2.xml"
    )
    _edit(path, {"op": "cols", "sheet": "Archive", "cols": column, **change})
    seen: dict[str, dict[str, str]] = {}
    for tag in re.findall(r"<col ([^>]*)/>", _part(path, "xl/worksheets/sheet2.xml")):
        found = dict(re.findall(r'(\w+)="([^"]*)"', tag))
        for number in range(int(found["min"]), int(found["max"]) + 1):
            assert "ABCDEF"[number - 1] not in seen
            seen["ABCDEF"[number - 1]] = found
    first, _, last = column.partition(":")
    wanted = "ABCDEF"["ABCDEF".index(first) : "ABCDEF".index(last or first) + 1]
    for letter in "BCD":
        width = "29" if letter in wanted and "width" in change else "18"
        assert float(seen[letter]["width"]) == float(width)
        assert (seen[letter].get("hidden") == "1") == (letter in wanted and "hidden" in change)


def _plan(folder: Path) -> Path:
    path = _book(folder)
    book = load_workbook(path)
    sheet = book.create_sheet("Plan")
    for row in (["Item", "Budget", "Actual"], ["a", 60, 10], ["b", 90, 20]):
        sheet.append(row)
    sheet.add_table(Table(displayName="Plan1", ref="A1:C3"))
    sheet["E1"] = "=SUM(Plan1[Actual])"
    sheet["E2"] = "=SUM(Plan1[[#Data],[Budget]:[Actual]])"
    sheet["E3"] = '=IF(A2="Plan1[Actual]",1,0)'
    book.defined_names["Spent"] = DefinedName("Spent", attr_text="Plan1[Actual]")
    book.save(path)
    tools = {tool.__name__: tool for tool in build_spreadsheet_tools(folder)}
    tools["RecalculateSpreadsheet"](path=path.name)
    return path


@pytest.mark.parametrize(
    ("formula", "text", "stops"),
    [
        ("SUM(Plan1[Actual])", "", True),
        ("ROWS(plan1)", "", True),
        ('SUM(INDIRECT("Plan1[Actual]"))', "", True),
        ("SUM(INDIRECT(Summary!$A$1))", "Plan1[Actual]", True),
        ("ROWS(INDIRECT(Summary!$A$1))", " Plan1 ", True),
        ('SUM(INDIRECT("Pl"&"an1[Actual]"))', "", True),
        ('SUM(INDIRECT("Other1["&Summary!$A$1&"]"))', "Actual", True),
        ("SUM(INDIRECT(Summary!$A$1))", "Other1[Actual]", False),
        ("SUM(INDIRECT(Summary!$B$1))", "Plan1[Actual]", False),
        ('HYPERLINK("#Plan1","go")', "", True),
        ("HYPERLINK(Summary!$A$1)", "#Plan1", True),
        ('HYPERLINK("#"&"Plan1[Actual]","go")', "", True),
        ('HYPERLINK("Plan1.xlsx","Plan1")', "", False),
        ("SUM(Other1[Plan1])", "", False),
        ("SUM([1]!Plan1[Actual])", "", False),
        ('"Plan1[Actual]"', "", False),
    ],
)
def test_a_table_that_is_in_use_keeps_its_sheet(
    tmp_path: Path, formula: str, text: str, stops: bool
) -> None:
    path = _plan(tmp_path)
    book = load_workbook(path)
    book.defined_names["Spent"] = DefinedName("Spent", attr_text=formula)
    book["Summary"]["A1"] = text or None
    book.save(path)
    original = path.read_bytes()
    drop = {"op": "delete_sheet", "sheet": "Plan"}
    if stops:
        with pytest.raises(ValueError, match="still uses .*'Plan'.*name Spent|name Spent: "):
            _edit(path, drop)
        assert path.read_bytes() == original
    else:
        _edit(path, drop)
        path.write_bytes(original)
    _edit(path, {"op": "name", "name": "Spent", "ref": "Summary!$B$1"}, drop)


def test_a_heading_takes_its_column_and_formulas_along(tmp_path: Path) -> None:
    """Bug 327: the old names stayed, so a new formula read another column."""
    path = _plan(tmp_path)
    result = _cells(
        path,
        {"sheet": "Plan", "at": "B1", "rows": [["Actual", "Budget [m]"]]},
        {"sheet": "Plan", "at": "F1", "rows": [["=SUM(Plan1[Actual])"]]},
    )
    assert result["receipt"]["collateral"] == []
    sheet = load_workbook(path)["Plan"]
    assert sheet.tables["Plan1"].column_names == ["Item", "Actual", "Budget [m]"]
    assert sheet["E1"].value == "=SUM(Plan1[Budget '[m']])"
    assert sheet["E2"].value == "=SUM(Plan1[[#Data],[Actual]:[Budget '[m']]])"
    assert sheet["E3"].value == '=IF(A2="Plan1[Actual]",1,0)'
    assert load_workbook(path).defined_names["Spent"].attr_text == "Plan1[Budget '[m']]"
    values = load_workbook(path, data_only=True)["Plan"]
    # The old formulas still read their columns, and the new one the column it names now.
    assert [values[cell].value for cell in ("E1", "E2", "F1")] == [30, 180, 150]


def test_a_text_that_names_a_column_follows_or_stops_the_heading(tmp_path: Path) -> None:
    path = _plan(tmp_path)
    swap = {"sheet": "Plan", "at": "B1", "rows": [["Actual", "Budget"]]}
    formulas = [['=SUM(INDIRECT("Plan1[Actual]"))'], ['=SUM(INDIRECT("Plan1["&A9&"]"))']]
    _cells(path, {"sheet": "Plan", "at": "A9", "rows": [["Actual"]]})
    _cells(path, {"sheet": "Plan", "at": "G1", "rows": formulas})
    original = path.read_bytes()
    with pytest.raises(ValueError, match=r"Plan!G2: .*INDIRECT.*builds"):
        _cells(path, swap)
    assert path.read_bytes() == original
    _cells(path, {"sheet": "Plan", "at": "G2", "rows": [["none"]]})
    _cells(path, swap)
    assert load_workbook(path)["Plan"]["G1"].value == '=SUM(INDIRECT("Plan1[Budget]"))'


def test_an_address_of_a_column_is_followed() -> None:
    from coscribe.tools.office.xlsx.table_headings import _renamed

    tables = {"plan1": {"actual": "Budget", "budget": "Actual"}}
    for formula in (
        '=SUM(INDIRECT("{}"))',
        "=SUM({})",
        "=SUM('[Other.xlsx]Sheet1'!Plan1[Actual],[1]!Plan1[Actual],{})",
        '=HYPERLINK("#{}","Plan1[Actual]")',
    ):
        new = _renamed(formula.format("Plan1[Actual]"), tables)
        assert new == formula.format("Plan1[Budget]")


def test_a_range_of_sheets_in_another_file_is_no_column() -> None:
    from coscribe.tools.office.xlsx.table_headings import _renamed

    formula = "SUM([1]Jan:Mar!A1,[1]Jan!A1)+[1]+SUM([1]:Jan!A1)"
    assert _renamed(formula, {"plan1": {"1": "New"}}, "Plan1") == (
        "SUM([1]Jan:Mar!A1,[1]Jan!A1)+[New]+SUM([New]:Jan!A1)"
    )
    assert tables_in("SUM([1]Jan:Mar!A1)") == set()


def test_a_table_name_that_begins_with_a_backslash_is_read_whole() -> None:
    from coscribe.tools.office.xlsx.table_headings import _renamed

    formula = r'=SUM(\Plan1[Actual],Plan1[Actual],INDIRECT("\Plan1[Actual]"))'
    assert _renamed(formula, {"plan1": {"actual": "Budget"}}) == (
        r'=SUM(\Plan1[Actual],Plan1[Budget],INDIRECT("\Plan1[Actual]"))'
    )
    assert _renamed(formula, {r"\plan1": {"actual": "Budget"}}) == (
        r'=SUM(\Plan1[Budget],Plan1[Actual],INDIRECT("\Plan1[Budget]"))'
    )


SWAP = {"sheet": "Plan", "at": "B1", "rows": [["Actual", "Budget"]]}


@pytest.mark.parametrize(
    ("argument", "text", "stops"),
    [
        ("Plan!$A$9", "Plan1[Actual]", True),
        ("Plan!$A$9", "plan1[[#Data],[Actual]]", True),
        ("Plan!$A$9", '="Plan1[Act"&"ual]"', True),
        ("Plan!$A$9", "Other1[Actual]", False),
        ("Plan!$A$9", "Plan1[Item]", False),
        ("Plan!$A$8", "Plan1[Actual]", False),
    ],
)
@pytest.mark.parametrize("place", ["name", "cell"])
def test_an_address_in_a_cell_stops_the_heading(
    tmp_path: Path, place: str, argument: str, text: str, stops: bool
) -> None:
    path = _plan(tmp_path)
    _cells(path, {"sheet": "Plan", "at": "A8", "rows": [["Other1[Item]"], [text]]})
    original = _far(path, place, f"SUM(INDIRECT ({argument}))")
    if stops:
        with pytest.raises(ValueError, match="(name Far|cell Summary!G7): .*from Plan!A9"):
            _cells(path, SWAP)
        assert path.read_bytes() == original
    # A text of this call names the column as it will be.
    _cells(path, SWAP, {"sheet": "Plan", "at": "A9", "rows": [["Plan1[Budget]"]]})


@pytest.mark.parametrize("argument", BUILT)
@pytest.mark.parametrize("place", ["name", "list", "cell"])
def test_an_address_that_a_formula_builds_stops_a_heading(
    tmp_path: Path, place: str, argument: str
) -> None:
    path = _plan(tmp_path)
    original = _far(path, place, f"SUM(INDIRECT({argument}))")
    with pytest.raises(ValueError, match="(name Far|Summary!C5|Summary!G7).*: .*INDIRECT"):
        _cells(path, SWAP)
    assert path.read_bytes() == original


@pytest.mark.parametrize("link", ["HYPERLINK(Stored)", 'HYPERLINK("#"&Stored,"go")'])
def test_a_link_that_a_formula_builds_stops_a_heading(tmp_path: Path, link: str) -> None:
    path = _plan(tmp_path)
    _far(path, "name", link)
    with pytest.raises(ValueError, match="name Far: .*HYPERLINK"):
        _cells(path, SWAP)
    _far(path, "name", 'HYPERLINK("https://example.com/"&Stored)')
    _cells(path, SWAP)


def test_a_link_of_a_cell_follows_a_heading(tmp_path: Path) -> None:
    from openpyxl.worksheet.hyperlink import Hyperlink

    path = _plan(tmp_path)
    book = load_workbook(path)
    sheet = book["Summary"]
    sheet["F4"].hyperlink = Hyperlink(ref="F4", location="Plan1[Actual]")
    sheet["F5"].hyperlink = Hyperlink(ref="F5", target="#Plan1%5BActual%5D")
    sheet["F6"].hyperlink = Hyperlink(ref="F6", target="other.xlsx", location="Plan1[Actual]")
    book.save(path)
    result = _cells(path, {"sheet": "Plan", "at": "B1", "rows": [["Actual", "Budget"]]})
    assert result["receipt"]["collateral"] == []
    sheet = load_workbook(path)["Summary"]
    assert sheet["F4"].hyperlink.location == "Plan1[Budget]"
    assert sheet["F5"].hyperlink.target == "#Plan1%5BBudget%5D"
    assert sheet["F6"].hyperlink.location == "Plan1[Actual]"


def test_a_conditional_format_follows_a_heading(tmp_path: Path) -> None:
    from openpyxl.formatting.rule import ColorScaleRule, FormulaRule

    path = _plan(tmp_path)
    book = load_workbook(path)
    rules = book["Plan"].conditional_formatting
    rules.add("E1:E3", FormulaRule(formula=['SUM(INDIRECT("Plan1[Actual]"))>100']))
    ends = {"start_type": "min", "start_color": "FFFFFF", "end_color": "FF0000"}
    value = 'SUM(INDIRECT("Plan1[Actual]"))'
    rules.add("B2:B3", ColorScaleRule(**ends, end_type="formula", end_value=value))
    book.save(path)
    result = _cells(path, {"sheet": "Plan", "at": "B1", "rows": [["Actual", "Budget"]]})
    assert result["receipt"]["collateral"] == []
    saved = {str(a.sqref): a.rules[0] for a in load_workbook(path)["Plan"].conditional_formatting}
    assert saved["E1:E3"].formula == ['SUM(INDIRECT("Plan1[Budget]"))>100']
    assert saved["B2:B3"].colorScale.cfvo[1].val == 'SUM(INDIRECT("Plan1[Budget]"))'


def test_a_link_with_an_encoded_sheet_name_follows(tmp_path: Path) -> None:
    from openpyxl.worksheet.hyperlink import Hyperlink

    path = _book(tmp_path)
    _edit(path, _rename("Sales", "收入"))
    book = load_workbook(path)
    book["Summary"]["F4"] = "go"
    book["Summary"]["F4"].hyperlink = Hyperlink(ref="F4", target="#%E6%94%B6%E5%85%A5!A1")
    book.save(path)
    with pytest.raises(ValueError, match=r"link on Summary \(#'?收入'?!A1\)"):
        _edit(path, {"op": "delete_sheet", "sheet": "收入"})
    _edit(path, _rename("收入", "Revenue"))
    assert load_workbook(path)["Summary"]["F4"].hyperlink.target == "#Revenue!A1"


def test_a_link_into_another_file_keeps_its_sheet(tmp_path: Path) -> None:
    from openpyxl.worksheet.hyperlink import Hyperlink

    path = _book(tmp_path, "link")
    book = load_workbook(path)
    book["Summary"]["F4"] = "other"
    book["Summary"]["F4"].hyperlink = Hyperlink(ref="F4", target="other.xlsx", location="Sales!A1")
    book.save(path)
    _edit(path, _rename("Sales", "Revenue"))
    sheet = load_workbook(path)["Summary"]
    assert sheet["F3"].hyperlink.location == "Revenue!A1"
    assert sheet["F4"].hyperlink.location == "Sales!A1"


def test_a_number_as_a_heading_becomes_text(tmp_path: Path) -> None:
    path = _plan(tmp_path)
    _cells(path, {"sheet": "Plan", "at": "B1", "rows": [[2026]]})
    sheet = load_workbook(path)["Plan"]
    assert sheet["B1"].value == "2026" and sheet.tables["Plan1"].column_names[1] == "2026"


@pytest.mark.parametrize("heading", ["item", "", "=1+1"])
def test_a_heading_that_a_table_cannot_have_is_refused(tmp_path: Path, heading: str) -> None:
    path = _plan(tmp_path)
    original = path.read_bytes()
    with pytest.raises(ValueError, match="heading"):
        _cells(path, {"sheet": "Plan", "at": "B1", "rows": [[heading]]})
    assert path.read_bytes() == original


@pytest.mark.parametrize(
    ("formula", "found"),
    [
        ("MAP(A1:A2,INDIRECT)", [("", None)]),
        ('LET(x,_xleta.INDIRECT,x("Sales!A1"))', [("", None)]),
        ("SUM(INDIRECT(IF(1,INDIRECT(B2),3)))", [("B2", None), ("", None)]),
        ("INDIRECT('a,(b'!$A$1,FALSE)", [("$A$1", None)]),
        ("INDIRECT(T[a,(b])", [("", None)]),
        # The last column of a sheet is XFD and the last row 1048576. The others are names.
        ("INDIRECT(XFD1048576)", [("XFD1048576", None)]),
        ("INDIRECT(XFE1)", [("", None)]),
        ("INDIRECT(A1048577)", [("", None)]),
        ("INDIRECT(\u212a1)", [("", None)]),  # The sign for kelvin is no column K.
        ("INDIRECT(A1\u0663)", [("", None)]),
        ('INDIRECT("a""b!A1")', [("", 'a"b!A1')]),
        ('"INDIRECT(1&2)"&Indirect!A1&Indirect[a]', []),
    ],
)
def test_each_reader_of_an_address_is_found(formula: str, found: list[Any]) -> None:
    assert [(a.cell, a.text) for a in addresses(formula)] == found


@pytest.mark.parametrize("place", ["target", "location"])
def test_an_empty_cell_with_a_link_stays_empty(tmp_path: Path, place: str) -> None:
    from openpyxl.worksheet.hyperlink import Hyperlink

    from coscribe.tools.office.xlsx.toolkit import SpreadsheetToolkit

    path = _book(tmp_path)
    book = load_workbook(path)
    address = {"target": "https://example.com/gate", "location": "Sales!B9"}[place]
    # The second cell shows its own address, which is a text of the file. So does the third, where
    # Python has one object for each of the short texts.
    book["Summary"]["B4"] = "a"
    book["Summary"]["B4"].hyperlink = Hyperlink(ref="B4", target="a")
    for at, text in (("B2", "Gate"), ("B3", address)):
        book["Summary"][at] = text
        book["Summary"][at].hyperlink = Hyperlink(ref=at, **{place: address})
        book["Summary"][at]._style = book["Summary"]["A1"]._style
    book.save(path)

    def shown() -> int:
        return SpreadsheetToolkit(tmp_path).read_xlsx(path.name, "Summary").count(address)

    _cells(path, {"sheet": "Summary", "at": "B2", "rows": [[None]]})
    assert shown() == 1
    # This edit writes the workbook anew.
    _edit(path, {"op": "add_sheet", "name": "Extra"})
    assert shown() == 1
    assert _xml(path).count(f">{address}<") == 1
    assert "| a |" in SpreadsheetToolkit(tmp_path).read_xlsx(path.name, "Summary")
    assert 'ref="B2"' in _xml(path)

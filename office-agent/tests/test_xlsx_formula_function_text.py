"""Names of functions in the text a formula returns are not function calls."""

from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import pytest
from openpyxl import Workbook

from coscribe.tools.office.xlsx.blocks import parse_blocks
from coscribe.tools.office.xlsx.calc import recalculate
from coscribe.tools.office.xlsx.engine_openpyxl import write_block


def test_native_formula_and_its_cached_result_keep_function_names_in_text(tmp_path: Path) -> None:
    book = Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.title = "Sales"
    formulas = [
        ('=IF(A1=1,"XLOOKUP(","No match")', "XLOOKUP("),
        ('=IF(A1=1,"FILTER(","No match")', "FILTER("),
        ('="Show ""TEXTJOIN("" then ""SORT("" here"', 'Show "TEXTJOIN(" then "SORT(" here'),
        ('=IF(A1=2,"SEQUENCE(","普通文字")', "普通文字"),
    ]
    rows = [[1, {"f": f}] for f, _ in formulas]
    (block,) = parse_blocks([{"sheet": "Sales", "rows": rows}])
    write_block(book, block)
    path = tmp_path / "report.xlsx"
    book.save(path)
    assert recalculate(path)["total_errors"] == 0
    with ZipFile(path) as source:
        root = ET.fromstring(source.read("xl/worksheets/sheet1.xml"))
    for row, (formula, displayed) in enumerate(formulas, start=1):
        cell = root.find(f".//{{*}}c[@r='B{row}']")
        assert cell is not None and cell.get("t") == "str"
        assert cell.findtext("{*}f") == formula[1:]
        assert cell.findtext("{*}v") == displayed


def test_real_calls_beside_literal_text_keep_their_single_prefix_and_spacing() -> None:
    f = '=IF(A1=1, "XLOOKUP(", textjoin (",",TRUE,A1,B1))'
    already = '=_xlfn.TEXTJOIN(",",TRUE,"TEXTJOIN(",A1)'
    (block,) = parse_blocks([{"sheet": "S", "rows": [[f, already]]}])
    assert [c.value for c in block.cells[0]] == [
        f.replace("textjoin (", "_xlfn.TEXTJOIN ("),
        already,
    ]


@pytest.mark.parametrize(
    "formula",
    [
        '=IF(A1=1,"FILTER(",FILTER(B1:B2,B1:B2>0))',
        '=IF(A1=1,"hello",_xlfn._xlws.FILTER(B1:B2,B1:B2>0))',
        """=IF('Sales"Q1'!A1=1,"hi",FILTER(B1:B2,B1:B2>0))""",
    ],
)
def test_a_genuine_dynamic_call_still_refuses_the_whole_block(formula: str) -> None:
    with pytest.raises(ValueError, match="uses FILTER"):
        parse_blocks([{"sheet": "S", "rows": [[formula]]}])


def test_real_calls_after_an_escaped_bracket_in_a_table_header_keep_their_prefix(
    tmp_path: Path,
) -> None:
    from openpyxl.worksheet.table import Table

    book = Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.title = "Sales"
    sheet.append(['a]"b', "Amount"])
    sheet.append([1, 21])
    sheet.append([2, 34])
    sheet.add_table(Table(displayName="Table1", ref="A1:B3"))
    ref = """Table1[[a']"b]]"""
    formula = f'=IF(SUM({ref})>0,XLOOKUP(1,A2:A3,B2:B3),"XLOOKUP(")'
    (block,) = parse_blocks([{"sheet": "Sales", "at": "D1", "rows": [[formula]]}])
    write_block(book, block)
    path = tmp_path / "table.xlsx"
    book.save(path)
    with ZipFile(path) as source:
        table = ET.fromstring(source.read("xl/tables/table1.xml"))
        cells = ET.fromstring(source.read("xl/worksheets/sheet1.xml"))
    assert [c.get("name") for c in table.findall(".//{*}tableColumn")] == ['a]"b', "Amount"]
    stored = cells.findtext(".//{*}c[@r='D1']/{*}f")
    assert stored == f'IF(SUM({ref})>0,_xlfn.XLOOKUP(1,A2:A3,B2:B3),"XLOOKUP(")'


@pytest.mark.parametrize(
    "ref",
    [
        """Table1[[a']"b]]""",
        """Table1[[a'["b]]""",
        """Table1[[quote''name']"b]]""",
    ],
)
def test_escaped_header_marks_cannot_hide_a_later_real_spill_function(ref: str) -> None:
    with pytest.raises(ValueError, match="uses FILTER"):
        parse_blocks(
            [{"sheet": "Sales", "rows": [[f'=IF(SUM({ref})>0,FILTER(A2:A3,A2:A3>0),"none")']]}]
        )


def test_a_function_name_inside_a_table_header_or_string_is_never_normalized() -> None:
    ref = """Table1[[a']"FILTER(]]"""
    formula = f'=SUM({ref})+LEN("XLOOKUP(")'
    (block,) = parse_blocks([{"sheet": "Sales", "rows": [[formula]]}])
    assert block.cells[0][0].value == formula

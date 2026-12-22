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

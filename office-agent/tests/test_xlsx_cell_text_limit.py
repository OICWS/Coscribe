"""A long text cell must not be silently truncated on the way into Excel."""

from pathlib import Path
from typing import Any

import pytest
from openpyxl import Workbook

from coscribe.tools.office.xlsx import build_spreadsheet_tools
from coscribe.tools.office.xlsx.blocks import parse_blocks

_LIMIT = 32_767


@pytest.mark.parametrize("how", ["plain", "object", "literal", "csv"])
def test_write_cells_refuses_an_overlong_cell_without_changing_the_file(
    tmp_path: Path, how: str
) -> None:
    book = Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.title = "Data"
    sheet["B1"] = "untouched"
    path = tmp_path / "report.xlsx"
    book.save(path)
    original = path.read_bytes()
    text = "字" * _LIMIT + "完"
    block: dict[str, Any] = {"sheet": "Data", "at": "B1"}
    if how == "csv":
        (tmp_path / "input.csv").write_text(f"new,{text}\n", encoding="utf-8")
        block["from_csv"] = "input.csv"
    else:
        value = {"object": {"v": text}, "literal": {"v": "=" + text, "text": True}}.get(how, text)
        block["rows"] = [["new", value]]
    write = {tool.__name__: tool for tool in build_spreadsheet_tools(tmp_path)}["WriteCells"]
    with pytest.raises(ValueError, match=r"blocks\[0\]\.rows\[0\]\[1\].*32,767"):
        write(path=path.name, blocks=[block], overwrite=True)
    assert path.read_bytes() == original
    assert list(tmp_path.glob("*.xlsx")) == [path]


def test_limit_and_normal_formula_and_literal_are_unchanged() -> None:
    en = "x" * (_LIMIT - 4) + "tail"
    zh = "=" + "字" * (_LIMIT - 2) + "完"
    (block,) = parse_blocks(
        [
            {
                "sheet": "Data",
                "rows": [[en, {"v": zh, "text": True}, {"f": "1+2"}, {"v": "普通"}]],
            }
        ]
    )
    first, literal, formula, short = block.cells[0]
    assert first.value == en and literal.value == zh and literal.text
    assert formula.value == "=1+2" and not formula.text
    assert short.value == "普通"

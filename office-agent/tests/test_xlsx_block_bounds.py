"""A WriteCells block cannot start, expand, or fill beyond Excel's worksheet grid."""

from pathlib import Path
from typing import Any

import pytest
from openpyxl import Workbook

from coscribe.tools.office.xlsx import build_spreadsheet_tools
from coscribe.tools.office.xlsx.blocks import parse_blocks


@pytest.mark.parametrize(
    "extra",
    [
        {"at": "XFE1"},
        {"at": "XFD1", "rows": [[1, 2]]},
        {"at": "A1048577"},
        {"at": "A1048576", "rows": [[1], [2]]},
        {"at": "A1048576", "fill_down_to": 1048577},
        {"like": "XFE1"},
        {"like_row": 1048577},
    ],
)
def test_block_rejects_an_out_of_grid_cell_before_workbook_loading(extra: dict[str, Any]) -> None:
    with pytest.raises(ValueError, match="A1:XFD1048576"):
        parse_blocks([{"sheet": "Sales", "rows": [[1]], **extra}])


def test_partial_second_block_does_not_change_the_source(tmp_path: Path) -> None:
    path = tmp_path / "input.xlsx"
    workbook = Workbook()
    assert workbook.active is not None
    workbook.active.title = "Sales"
    workbook.active["A1"] = "untouched"
    workbook.save(path)
    original = path.read_bytes()
    write = next(
        tool for tool in build_spreadsheet_tools(tmp_path) if tool.__name__ == "WriteCells"
    )

    with pytest.raises(ValueError, match="A1:XFD1048576"):
        write(
            path=path.name,
            blocks=[
                {"sheet": "Sales", "at": "B1", "rows": [[7]]},
                {"sheet": "Sales", "at": "XFD1", "rows": [[1, 2]]},
            ],
        )

    assert path.read_bytes() == original
    assert list(tmp_path.iterdir()) == [path]


def test_last_cell_and_a_block_ending_at_the_edge_remain_valid() -> None:
    corner, block = parse_blocks(
        [
            {"sheet": "Sales", "at": "$xfd$1048576", "rows": [[1]], "like_row": 1048576},
            {"sheet": "Sales", "at": "XFC1048575", "rows": [[1, 2]], "fill_down_to": 1048576},
        ]
    )
    assert (corner.row, corner.col) == (1048576, 16384)
    assert (block.row, block.col, block.fill_down_to) == (1048575, 16383, 1048576)

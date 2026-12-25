"""`WriteCells`' `from_csv`: a CSV file of the workspace copied into a block, so a large
table is never retyped by the model."""

from __future__ import annotations

from io import StringIO
from typing import Any

from ..._workspace import WorkspaceScope
from .helpers import _coerce_cell

_CSV_ROWS = 100_000


def _csv_value(value: str) -> Any:
    """Numbers as numbers; text stays text, including text that starts with `=`: a downloaded
    file's cell is data, never a formula to run."""
    from openpyxl.cell.cell import ERROR_CODES

    if not value.strip():
        return None
    if value.startswith("=") or value.strip().upper() in ERROR_CODES:
        return {"v": value, "text": True}
    return _coerce_cell(value)


def decode_csv(raw: bytes) -> tuple[str, str]:
    """A CSV file's text and the encoding it was in: UTF-8, or GB18030 as Excel saves one on a
    Chinese system. Bytes valid in both are UTF-8. Raises `UnicodeDecodeError` for neither."""
    try:
        return raw.decode("utf-8-sig"), "utf-8"
    except UnicodeDecodeError:
        return raw.decode("gb18030"), "gb18030"


def _csv_rows(scope: WorkspaceScope, name: Any) -> list[list[Any]]:
    """A CSV file's rows, blank lines kept so row offsets match the file."""
    import csv

    if not isinstance(name, str) or not name:
        raise ValueError("`from_csv` is the path of a CSV file in the workspace")
    rows: list[list[Any]] = []
    text, _ = decode_csv(scope.resolve(name).read_bytes())
    # Only the CSV reader knows whether a line break is inside a quoted field.
    for row in csv.reader(StringIO(text, newline="")):
        if len(rows) == _CSV_ROWS:
            raise ValueError(f"{name} has more than {_CSV_ROWS} rows, more than a block takes")
        rows.append([_csv_value(value) for value in row])
    while rows and not any(v is not None for v in rows[-1]):
        rows.pop()
    return rows


def expand_blocks(scope: WorkspaceScope, blocks: Any) -> Any:
    """The blocks with each `from_csv` replaced by the CSV file's rows."""
    if not isinstance(blocks, list):
        return blocks
    expanded = []
    for i, block in enumerate(blocks):
        if isinstance(block, dict) and "from_csv" in block:
            if "rows" in block:
                raise ValueError(f"blocks[{i}]: give `rows` or `from_csv`, not both")
            rest = {k: v for k, v in block.items() if k != "from_csv"}
            block = {**rest, "rows": _csv_rows(scope, block["from_csv"])}
        expanded.append(block)
    return expanded

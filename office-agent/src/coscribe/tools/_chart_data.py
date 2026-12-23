"""Chart data shared by the tools that add a chart to a document: the
pipe-table the model writes, parsed into categories and series."""

from __future__ import annotations

import re

from .office.markdown_blocks import _is_separator_row, _split_table_row

CHART_TYPES = frozenset({"bar", "line", "pie"})


# A comma counts only where it groups thousands. "12,5" is 12.5 to one reader and a typing error to
# another, so it is refused instead of read as 125.
_NUMBER = re.compile(
    r"[+-]?(?:(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?"
)


def _number(text: str) -> float:
    if not _NUMBER.fullmatch(text):
        raise ValueError(text)
    return float(text.replace(",", ""))


def parse_chart_table(content: str, tool_name: str) -> tuple[list[str], dict[str, list[float]]]:
    """Parse a pipe-table (a markdown table) into
    categories (first column) and series (remaining columns, keyed by their
    header cell) -- avoids a list/dict-typed tool parameter entirely, since
    no tool in this package uses one: aisuite's Gemini schema inference has
    broken on less exotic type hints than that (see this module's and
    office/xlsx's `Optional[int]` comments), so a plain pipe-table
    string is the safer, already-proven shape."""
    rows: list[list[str]] = []
    separated = False
    for raw_line in content.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        cells = _split_table_row(line)
        if cells is None:
            raise ValueError(
                f"{tool_name} data must be pipe-table rows only (`| cell | cell |`), "
                f"got: {line!r}"
            )
        if len(rows) <= 1 and not separated and _is_separator_row(cells):
            separated = True
            continue
        rows.append(cells)

    if len(rows) < 2:
        raise ValueError(f"{tool_name} data needs a header row plus at least one data row")
    header, *data_rows = rows
    if len(header) < 2:
        raise ValueError(
            f"{tool_name} data needs a category column plus at least one data column"
        )

    if any(any(row[len(header) :]) for row in data_rows):
        raise ValueError(f"{tool_name} data has a row with more cells than its header row")

    series_names = header[1:]
    categories = [row[0] for row in data_rows]
    series: dict[str, list[float]] = {}
    for name in series_names:
        if name in series:
            raise ValueError(f"{tool_name} data needs distinct series names; {name!r} is repeated")
        series[name] = []
    for row in data_rows:
        for index, name in enumerate(series_names, start=1):
            raw_value = row[index] if index < len(row) else ""
            try:
                series[name].append(_number(raw_value.strip()))
            except ValueError:
                raise ValueError(
                    f"{tool_name} data cell {raw_value!r} (column {name!r}) is not numeric; "
                    "write 1234.5 or 1,234.5"
                ) from None
    return categories, series

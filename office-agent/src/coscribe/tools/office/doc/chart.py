"""A chart block of a Doc: a fenced block `chart`, whose first line names the kind (`bar`, `line` or
`pie`, then an optional title) and whose other lines are the data as a pipe table."""

from __future__ import annotations

from dataclasses import dataclass

from ..._chart_data import CHART_TYPES, parse_chart_table
from ..._doc_marker import doc_lines


@dataclass(frozen=True)
class Chart:
    kind: str
    title: str
    categories: list[str]
    series: dict[str, list[float]]


def piped(line: str) -> str:
    """A table row with the outer pipes, which Markdown lets it leave out."""
    row = line.strip()
    if not row.startswith("|"):
        row = "| " + row
    if not row.endswith("|") or row.endswith("\\|"):
        row += " |"
    return row


def chart_lines(block_text: str) -> list[str]:
    """The lines inside the fence that hold something: the kind and title, then the data."""
    lines = doc_lines(block_text.strip())
    closed = lines[-1].strip().startswith(("```", "~~~"))
    return [line.strip() for line in lines[1 : -1 if closed else None] if line.strip()]


def parse_chart(block_text: str) -> Chart:
    """The chart a block holds; `ValueError`, with text that is safe to show, when it is not one."""
    if not block_text.lstrip().startswith(("```", "~~~")):
        raise ValueError("A chart is a fenced block that opens with ```chart")
    first, *rows = chart_lines(block_text) or [""]
    kind, _, title = first.partition(" ")
    if kind.lower() not in CHART_TYPES:
        raise ValueError(f"A chart is {', '.join(sorted(CHART_TYPES))}: the first line names one")
    categories, series = parse_chart_table("\n".join(piped(row) for row in rows), "chart")
    if kind.lower() == "pie" and len(series) > 1:
        raise ValueError("A pie chart has one data column besides the category column")
    return Chart(kind.lower(), title.strip(), categories, series)

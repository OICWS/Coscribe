"""What openpyxl writes in a form the workbook schema doesn't allow, put right where it writes it.
Excel opens such a file, but Microsoft's own check rejects it, and so may a program that uses it."""

from __future__ import annotations

_FONT = (
    "b",
    "i",
    "strike",
    "condense",
    "extend",
    "outline",
    "shadow",
    "u",
    "vertAlign",
    "sz",
    "color",
    "name",
    "family",
    "charset",
    "scheme",
)


def write_in_schema_order() -> None:
    """For every workbook written after. Reading doesn't depend on the order."""
    from openpyxl.chart.pie_chart import ProjectedPieChart
    from openpyxl.pivot.table import TableDefinition
    from openpyxl.styles.fonts import Font

    Font.__elements__ = _FONT
    pie = [name for name in ProjectedPieChart.__elements__ if name != "ofPieType"]
    ProjectedPieChart.__elements__ = ("ofPieType", *pie)
    # The relationship to the pivot table's cache is in the part beside it, not in the table.
    TableDefinition.__attrs__ = tuple(name for name in TableDefinition.__attrs__ if name != "id")

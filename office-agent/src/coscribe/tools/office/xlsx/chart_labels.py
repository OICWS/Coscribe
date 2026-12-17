"""Data labels that carry their own text. openpyxl's data label has no `tx`, so it can neither
write a point's name as its label nor keep one a workbook already has: a quadrant chart's item
names would vanish the first time the workbook is saved again. A label class with `tx` takes the
place of openpyxl's in the one list that holds labels, for reading and for writing."""

from __future__ import annotations

from typing import Any

_ELEMENTS = (
    "idx",
    "tx",
    "numFmt",
    "spPr",
    "txPr",
    "dLblPos",
    "showLegendKey",
    "showVal",
    "showCatName",
    "showSerName",
    "showPercent",
    "showBubbleSize",
    "showLeaderLines",
    "separator",
)
_label_class: Any = None


def label_class() -> Any:
    """The data label class with `tx`, put in place for every workbook read or written after."""
    global _label_class
    if _label_class is not None:
        return _label_class
    from openpyxl.chart.label import DataLabel, DataLabelList
    from openpyxl.chart.text import Text
    from openpyxl.descriptors import Sequence, Typed

    class NamedLabel(DataLabel):
        tx = Typed(expected_type=Text, allow_none=True)
        __elements__ = _ELEMENTS
        # The class builder lists only this class's own nested values; the rest are inherited.
        __nested__ = DataLabel.__nested__
        __attrs__ = DataLabel.__attrs__

        def __init__(self, idx: int = 0, tx: Any = None, **rest: Any) -> None:
            self.tx = tx
            super().__init__(idx=idx, **rest)

    # A new descriptor in place of the list's own, so each label it reads or writes is this class.
    field: Any = Sequence(expected_type=NamedLabel, allow_none=True)
    field.name = "dLbl"
    setattr(DataLabelList, field.name, field)
    _label_class = NamedLabel
    return NamedLabel


def install_chart_readers() -> None:
    """Keep chart fields that openpyxl would drop when a later edit saves the file."""
    from openpyxl.chart.pie_chart import ProjectedPieChart
    from openpyxl.chart.plotarea import PlotArea

    label_class()
    if PlotArea.ofPieChart.expected_type is not ProjectedPieChart:
        return

    class JoinedPie(ProjectedPieChart):
        __elements__ = ProjectedPieChart.__elements__
        __nested__ = ProjectedPieChart.__nested__
        __attrs__ = ProjectedPieChart.__attrs__

        def __init__(self, serLines: Any = None, **rest: Any) -> None:
            # openpyxl creates default join lines but never assigns supplied ones,
            # leaving the class descriptor in place of the parsed ChartLines.
            super().__init__(serLines=serLines, **rest)
            if serLines is not None:
                self.serLines = serLines

    PlotArea.ofPieChart.expected_type = JoinedPie

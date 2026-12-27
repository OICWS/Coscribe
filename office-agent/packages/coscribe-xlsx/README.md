# coscribe-xlsx

Read-only Excel field comparison for Python 3.11.5 and later. This package reads
OOXML workbooks with openpyxl and lxml. It does not launch Excel or write files.

```python
from pathlib import Path
from coscribe_xlsx import Scope, snapshot

scope = Scope(snapshot(Path("original.xlsx")))
scope.requested.add(("Sales", "cell", "B4"))
report = scope.differences(snapshot(Path("candidate.xlsx")))
print(report.requested, report.collateral, report.unverified)
```

Fields have a sheet, a kind and a location. A cell value and its style are separate.
An unchanged target contributes no change. Differences include requested fields,
allowed consequences, collateral changes, unverified locations with reasons and
new formula errors. The comparison reports findings together, even if a writer
would refuse the edit. It does not prove that the new values are correct.

Settings, objects and parts without a field of their own are compared by content and reported
under the name the file gives them, such as `setting Sales!headerFooter` or `object Sales!C4`.
Two ways to write the same content are equal. Dates of the last save, calculation bookkeeping
and rows that Excel lays out again are not compared.

The app binds operations, runs the calculator and feature guard, and decides
whether to commit. Only after checking staged caches can the writer use
`verified_caches=True`. A standalone caller must leave that flag unset. When the
snapshots differ, the read-only report treats even unchanged cache bytes as
unverified because an input could have changed.

## Read saved cells

`read_sheet(path.read_bytes())` lists worksheets. Pass a worksheet and range
to read values and formulas in row order, including blank cells.

```python
from pathlib import Path
from coscribe_xlsx import read_sheet

data = Path("budget.xlsx").read_bytes()
for cell in read_sheet(data, "Sales", "B2:C2").cells:
    print(cell.address, cell.value, cell.formula, cell.cached_value, cell.cache_status)
```

Read up to 1,000 cells and 160,000 characters of cell content per call.
Dates and times use ISO format. A formula's cache is either missing or
unverified. The reader does not recalculate the workbook.

The app may use `open_workbook(..., formula_caches=...)` when it also needs
workbook layout: the formula workbook and saved values are decoded from one
worksheet XML pass. The cache status is still missing or unverified. This
option requires a full, formula-bearing workbook (not read-only/data-only).

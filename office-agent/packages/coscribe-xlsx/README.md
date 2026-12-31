# coscribe-xlsx

Inspect and verify Excel workbooks with Python 3.11.5 or later. The app and this
package use the same cell patcher, formula dependency tracker and cache checks.
The copy API works on an existing local `.xlsx` without launching Excel.

## Change existing input cells

Inspect the original file first. Ask for an exact sheet and a small range.
Bind the complete old value, including its type, to the inspected revision.

```python
from pathlib import Path
from coscribe_xlsx import CellReplacement, edit_copy, inspect_file

source = Path("budget.xlsx")
print(inspect_file(source).sheets)
page = inspect_file(source, "Sales", "B4")
cell, = page.cells
if cell.reason:
    raise ValueError(cell.reason)
if cell.value != 15:
    raise ValueError("Expected 15 units in Sales!B4")

output = Path("budget-updated.xlsx")
result = edit_copy(source, output, page.revision, [
    CellReplacement("Sales", cell.address, 15, 16),
])
print(result.receipt, result.changed_members)
saved = inspect_file(output, "Sales", "B4")
assert saved.revision == result.revision and saved.cells[0].value == 16
```

- `inspect_workbook(data, sheet, area)` and `edit_workbook(data, revision, operations)`
  take bytes. The revision is the lowercase SHA-256 of the full package.
  `edit_copy` checks the original again at publication and requires a new filename.
  An occupied output raises `FileExistsError`. A changed source or old value raises
  `StaleRevision`, a subclass of `EditRefused`.
- Read up to 1,000 cells per rectangle. Edit up to 100 distinct addresses in one
  batch. Each call allows 160,000 characters of content. Files are limited to
  64 MiB, 100 MiB expanded, 10,000 parts, 256 sheets and a 250,000-cell budget
  including expanded merges and hyperlinks.
- Supply numbers with at most 15 significant digits, booleans, literal strings
  (including ones starting with `=`) or `None` to clear. An existing blank with
  a stored cell element is eligible. No new cells, formulas, styles, rows or sheets.
  A target with a reason, duplicate address, type mismatch or unchanged value
  stops the entire batch.
- The writer refuses protected, signed, macro-enabled or unsupported workbooks.
  Formula targets, dates, merged cells, table headings, totals, rich text, links
  and cells with input validation rules are outside the input contract.
  Excel's extended validation rules are retained. Other worksheet extensions,
  including sparklines and extended conditional formatting, stop the copy.
  Reinspect after a conflict. Keep the original when a copy is refused.
- The patcher computes affected results with IronCalc. A separate check walks
  the formulas from the proposed inputs without trusting saved precedents.
  It accepts numeric arithmetic (`+`, `-`, `*`, `/`, parentheses), A1 references
  across sheets, and single-range `SUM`, `AVERAGE`, `MIN`, `MAX` and `COUNT`
  over numeric or blank cells when the stored results agree exactly. Numeric
  inputs, intermediate results and caches must stay within Excel's number range.
  Ambiguous XML numbers such as `1_1` are refused. A stale unrelated
  result or an unsupported formula anywhere in the workbook stops the copy.
  Unsupported formulas include array and dynamic formulas, conditional
  expressions and formulas that return text. The app's registered spreadsheet
  tools can calculate some conditional totals. The copy API also needs a
  second calculation for every result, so it refuses those totals by cell.
- Excel can store a formula filled down or across as one shared formula.
  The copy API accepts the same numeric operations in a complete rectangular
  group with one master at the top left. Relative references move on each
  axis, including on other sheets. A `$` keeps its row or column fixed.
  Excel may write an ordinary formula inside the shared range. Its text must
  match the translated master exactly, including spaces. The translation
  must also reproduce the master at its own address. For these workbooks
  the editor checks the original formula and chart caches before editing.
  The copy keeps each formula element in the range byte for byte and updates
  only affected caches. Blanks, constants, different formulas, overlapping
  groups, missing or duplicate masters, invalid ranges and more than 100 MiB
  of expanded shared formula text stop the copy at the named cell.
- Chart values must have a single row or column of direct references, with
  verifiable saved points. The check preserves the point layout. It compares the
  saved values, worksheet and chart XML, all other part bytes and the field
  receipt. Schema validation uses the fallback for Excel's compatibility
  markup and skips a choice with no fallback. The copy check compares the
  full XML, including those choices and Microsoft extensions.
  The wheel includes the repository's Ecma schemas and their notice.
  A refusal never falls back to rebuilding a workbook.

## Compare two workbooks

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

The app owns path grants and commit policy. Only a writer that checked staged
caches can use `verified_caches=True`. Leave that flag unset when comparing files. When the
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

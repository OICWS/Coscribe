# Edit inputs used by shared Excel formulas (shipped)

Excel often writes a formula once when filling a column. The first cell
has the formula and range. Other cells in that range refer to the same
index. Even an ordinary multiplication stored this way used to block a copy.

## Shipped

- The copy engine checks each worksheet for one top-left master and a
  complete rectangle for each shared index. It counts physical cells
  before translating references, so a large range cannot create cells.
- The app already uses openpyxl's formula translator (MIT). The copy
  verifier uses it on the original formulas for relative, fixed and
  mixed references, including ranges on other sheets. The numeric check
  and IronCalc must agree on affected cells and results.
- The writer keeps the exact bytes of the master and follower elements.
  The verifier checks these bytes alongside the complete parsed worksheet,
  cached values, chart points and every other package part. A broken group
  or unsupported expression stops the copy and names the cell.

## Reproduce with an Excel file

Download the original [WithThreeCharts.xlsx](https://github.com/apache/poi/blob/03550aa15dccae910fde11a45585cf3112892c58/test-data/spreadsheet/WithThreeCharts.xlsx)
from Apache POI. From `office-agent`, run
`python packages/coscribe-xlsx/tests/check_shared_formulas.py PATH/WithThreeCharts.xlsx`
with the workspace or installed engine. No workbook is bundled.

The check pins the original SHA-256 and edits a temporary copy. The shared
range is `Sheet1!E1:E6` with master `D1*D1`. Changing D3 from 7 to 11 moves
E3 from 49 to 121 and updates the two corresponding points in chart 3.
The test compares the full worksheet and chart after their XML declarations
and checks every other part byte for byte.

In a separate check, LibreOffice recalculated 14 temporary workbooks after
their formula values and chart caches were removed. All 90 formula values
and 336 numeric chart points agreed with the saved results.

## Not verified

Office — Opening and resaving the copies in Microsoft Excel on Windows.
The Microsoft Open XML SDK passed the originals and copies.

## Follow-ups

The numeric subset is unchanged. Shared groups with overwritten members,
array formulas, conditional functions and text results remain unsupported.

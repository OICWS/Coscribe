# Edit Excel copies with ordinary formulas inside shared ranges (shipped)

Excel can write a shared range and store a formula in full at a cell
inside it. The copy editor used to refuse the range even when the ordinary
formula matched the master translated to that cell.

## Shipped

- The editor checks that translating the master to its own address preserves
  its text. Each ordinary formula in the range must match the translation
  to its cell exactly. Blank cells, constants, overlapping groups and
  different formulas still stop the edit.
- For a workbook with such a range, the editor verifies the original
  calculation and chart caches before editing. The saved copy must retain
  the literal XML for every formula in the range, including ordinary ones.

## Reproduce

Download Apache POI's [WithTwoCharts.xlsx](https://github.com/apache/poi/blob/03550aa15dccae910fde11a45585cf3112892c58/test-data/spreadsheet/WithTwoCharts.xlsx).
From `office-agent`, run
`python packages/coscribe-xlsx/tests/check_shared_formulas.py PATH/WithTwoCharts.xlsx`.
The test checks the file hash and edits a temporary copy. E2 declares
E2:E3 as shared, while E3 contains the ordinary formula `D3*D3`.
Changing D3 from 7 to 11 moves E3 from 49 to 121 and updates both points
in chart 2. Apart from XML declarations, the test compares every other
byte of the worksheet and chart and every other workbook part.

The app, isolated wheel and MCP produced identical copies in 14 edits and
identical errors in 11 refusals. The Microsoft Open XML SDK checked all
84 source and output files from the successful cases. After removing the
saved results and chart caches from temporary copies of the original and
the 14 outputs, LibreOffice agreed on all 90 formula results and 360 points.

## Not verified

Opening and resaving the edited workbook in desktop Excel on Windows.

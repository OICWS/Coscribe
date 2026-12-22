# Report changes to worksheet direction during Excel verification (shipped)

A request to change one cell could also flip the sheet's reading direction without a finding.

## Shipped

- The shared XLSX comparison records the workbook windows that display each worksheet right to left. An omitted direction and explicit left-to-right compare equally.
- The sales-sheet-direction.xlsx regression checks the shared comparison and the local check_edit receipt. Changing only Sales!B2 passes. Flipping the direction as well reports direction Sales.

## Not verified

- Native Excel display and save behavior.

## Follow-ups

- None.

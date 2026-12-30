# A chart or a setting no longer rebuilds the workbook (shipped)

Why: Bugs 400 and 401 in #1898. `EditSpreadsheet` rebuilt the workbook for each operation, which lost
titles in mixed formats, page headers and custom data and gave a copy. A sheet was added to a
workbook with a locked structure without a word.

## Shipped
- Sheets, charts and settings go into the file's own parts (decision 0098). What can change a
  formula result, check boxes, and renamed or deleted sheets are still rebuilt.
- A workbook with a locked structure refuses a new, renamed or deleted sheet and names the lock.

## Not verified
Real Excel has not opened a file written this way.

# Workbook creation and conversion receipts (shipped)

A new workbook could overwrite a file that arrived while the tool was calculating. A protected copy could contain edits based on an obsolete workbook.

## Shipped
- WriteCells and EditSpreadsheet reserve the paths and publish new workbooks and guarded copies exclusively. A copy also checks the original revision before publication and keeps the existing field comparison.
- Receipts name the created workbook or the changes in the copy and give the output SHA-256. Copies and ConvertFile also report the source SHA-256.

## Not verified
- Native Windows Office conversion and visual fidelity of a converted document. The conversion hashes identify the files only.

## Follow-ups
- None for this change.

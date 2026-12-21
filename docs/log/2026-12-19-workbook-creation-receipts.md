# Workbook creation and conversion receipts (shipped)

A new workbook could overwrite a file that arrived while the tool was calculating. A protected copy could contain edits based on an obsolete workbook.

## Shipped
- WriteCells and EditSpreadsheet reserve the paths and publish new workbooks and guarded copies exclusively. A copy also checks the original revision before publication and keeps the existing field comparison.
- On Windows, guarded workbook copies and ConvertFile hold the source open for shared reading from the final digest check through exclusive publication. An existing writer blocks the save. The handle closes on success or failure.
- Linux CI checks the source again after linking. A conflict withdraws an unchanged staged link and preserves a competing output. Linux readers can see the link briefly before this check finishes.
- Receipts name the created workbook or the changes in the copy and give the output SHA-256. Copies and ConvertFile also report the source SHA-256.

## Not verified
- Native Windows Office conversion and visual fidelity of a converted document. The conversion hashes identify the files only.

## Follow-ups
- None for this change.

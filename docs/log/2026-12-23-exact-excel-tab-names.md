# Write cells on the worksheet named in the request (shipped)

Why: A leading or trailing space is part of an Excel tab name. Trimming it could
make a write or an overwrite warning point to a different, similarly named sheet.

## Shipped
- WriteCells keeps the full worksheet name when validating a block, checking for
  conflicts, writing the cells, and reporting which cells changed. Blank names,
  forbidden characters, and names over 31 characters remain invalid.

## Not verified
- Native Windows Excel was not tested. The cloud runner could verify the staged
  workbook but could not acquire the final file-publication lock.

## Follow-ups
- None.

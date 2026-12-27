# A new sheet no longer rebuilds the workbook (shipped)

Why: Bug 399 in #1898. Writing to a sheet that does not exist yet rebuilt the workbook. Titles in mixed
formats, page headers, sheet protection and custom data were lost, and the result went to a copy.

## Shipped
- `WriteCells` adds the sheet to the file's own parts (decision 0097). Every other part keeps its
  bytes, except the list of sheets, the style table and what the new values reach.
- A workbook that counts its sheets or already names the missing one is still rebuilt.

## Not verified
Real Excel has not opened a file written this way.

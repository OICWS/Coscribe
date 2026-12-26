# Preview and check can share one Office conversion (shipped)

An Office file could be laid out twice in one request, once for a preview and
again for CheckDocument. A new slide range could repeat a full export too.

## Shipped
- Microsoft Office, WPS and LibreOffice can reuse a complete PDF in memory for
  one reader in one turn. Each tool still resolves permissions, uses its own
  output path and runs its own checks. ConvertFile still verifies publication.
- Reuse requires the same source bytes, file identity, grants, program and
  applicable profile files. Linked or dynamic inputs, including spreadsheet
  formulas, and partial or hidden-slide exports take the fresh conversion path.
  Each reader can keep up to four layouts of at most 8 MiB each.
- Synthetic Word, Excel and PowerPoint tool calls with LibreOffice on Linux
  took four conversions for four versions, down from nine. The same three page
  checks ran and PowerPoint still checked the slides directly.

## Not verified
- Real Microsoft Office and WPS on Windows. The COM tests use a stand-in.

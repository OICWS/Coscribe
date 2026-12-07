# Grep searches every format and takes in SearchDocuments and SearchPdf (shipped)

Why: #1207 step 4, first half. One search tool, shaped like Claude Code's Grep, that works on the
office formats coscribe exists for.

## Shipped
- `Grep` searches text files by line, Word by paragraph and table cell, Excel by sheet and cell
  (saved values), PowerPoint by slide and PDF by page and line (`tools/_office_search.py`).
  New arguments: `ignore_case`, `output_mode` (`content`, `files_with_matches`, `count`),
  `context` (up to 10 lines, paragraphs or cells around a match), `head_limit` (up to 500) and
  `offset` for paging. A file that can't be read is listed in `skipped`, one searched only in
  part (over 200,000 lines or cells, or a PDF past 2,000 pages) in `partly_searched`. A call
  reads at most 100 Office or PDF files; the rest is named in `not_searched`, apart from the
  paging. `files_searched` says how many files were read.
- `SearchDocuments` and `SearchPdf` are gone; their ids (and `search_documents`, `search_pdf`)
  now run `Grep` (Collins chose this over keeping them for saved workflows). ReviewWork's
  reviewer gets `Grep` in their place.

## Not verified
- On Windows.
- A saved workflow that used `SearchPdf` or `SearchDocuments` now gets Grep's result, a dict
  instead of a list for SearchPdf; its checks may fail until it is saved again.

## Follow-ups
- In a real run the model once put its regex in `pattern`, as Claude Code's Grep names it;
  whether to take Claude Code's argument names (`pattern`, `glob`) is open, since an old call
  names `query`.
- A call by an old id gets Grep's defaults: SearchDocuments' case-insensitive match and
  SearchPdf's `*.pdf` filter are not carried over (no per-alias argument mapping exists).
- `Glob` sorted by modification time and able to list folders (the rest of step 4).

# Tags and alternative text of inserted PDF pages (shipped)

Why: `EditPdf` put pages from another PDF in without their tags. A screen reader then met pages
without headings, reading order or picture descriptions, and nothing said so. Bug 342 of #1609,
the second part of [page operations](2026-12-23-pdf-page-operations.md).

## Shipped
- An inserted page brings the branches of its own document's structure tree: headings, reading order,
  tables with their headers, links, picture descriptions and language. The other pages of that
  document leave nothing behind.
- They join the document's own tags in page order. A document without tags gets a tree that holds
  the inserted pages' tags. Moving pages keeps the reading order in step too.
  A document that reads its pages in another order on purpose keeps that order.
- A role, class or ID that means something else in the two documents keeps its own meaning.
- Tags that can't be copied faithfully (a damaged tree, unknown entries, a table cell whose header is
  on a page left out) stop the insert, with the file unchanged.

## Not verified
- Acrobat's accessibility check and a screen reader on Windows. The tags were read back with
  Poppler's `pdfinfo -struct` on files made by Chrome and LibreOffice.

## Known limits
- An inserted page can stand inside a group such as a section. A table, list or paragraph that runs
  on past it is read whole first.
- A section of this file stays one section when a move puts other pages between its own.

# Keep tagged PDF reading order on page extraction (shipped)

Extracting one page left a section pointing at a missing page and a stale parent tree entry even though the page looked unchanged.

## Shipped

- EditPdf checks page content against both directions of the tag mapping before pruning. It preserves inherited page ownership and logical order and checks the staged PDF before publication.
- Unsupported mappings stop the edit. The regression covers extraction, keeping both pages, changing the title and refusing an inconsistent mapping.

## Not verified

- Screen reader behavior and PDF/UA conformance.

## Follow-ups

- None for bug 36.

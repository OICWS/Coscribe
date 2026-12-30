# Word refuses a section deletion that would split a bookmark (shipped)

Why: A bookmark can start in one chapter and end in another. Removing just one endpoint
left an invalid range, even when a surviving cross-reference still showed its cached text.

## Shipped
- `EditDocumentStructure` checks the bookmark IDs inside a deletion before removing or
  marking any blocks. A split range refuses the edit without publishing a file.
- A bookmark wholly inside or outside the section does not block the deletion.

## Not verified
- Refreshing fields or accepting tracked deletions in Windows Word.

## Follow-ups
- None for this split-range guard. It does not resolve references to wholly deleted bookmarks.

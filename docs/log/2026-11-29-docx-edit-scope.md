# Reading a Word document says to change only what was asked (shipped)

Why: in OfficeVal dev task 011 the person asked to stop a table row from breaking across a page.
The agent fixed that, then removed five section breaks and the blank paragraphs between tables,
centred the cells vertically and evened out the last section's margins. The task's checks take
points off for each change nobody asked for, so it scored 0. The same happened in decks, fixed by
`docs/log/2026-11-29-pptx-edit-scope.md`.

## Shipped
- `read_docx`'s result ends with one paragraph. It says to change only what the person asked for,
  and that margins, sections, breaks, blank paragraphs, tables, cell alignment, spacing and fonts
  stay as they are. The prompt is not touched.

## Not verified
- How much it moves 011 is in the PR: two runs, against one run before.

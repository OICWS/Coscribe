# A search match in the chat opens its file at that place (shipped)

Why: #1197 asked that a search across Office files open a match where it was found. Grep already
returns the paragraph, cell, slide or page of each match (2026-12-02), but the chat showed its
result as raw JSON.

## Shipped
- `chatlog/grepReport.ts` reads a Grep result in any output mode (matches, files, counts) into
  files with their matches, and what was left out (more than shown, files not searched, files
  that could not be read). `matchLabel` names a place ("Slide 3", "Page 6", "Data!B4",
  "Paragraph 4", "Table 1, row 2", "Line 12").
- `chatlog/GrepMatches.tsx`, shown when the Grep row is opened, with the raw result folded below:
  each file's name opens it, and each match's place opens it there, at the slide, PDF page or
  sheet cell. A Word paragraph or a text line opens the file at its start, since no viewer goes
  to one.
- Checked live on DeepSeek on a folder with a Word, an Excel, a PowerPoint and a PDF file: asked
  to find "renewal", the model called Grep; "Slide 3" opened the deck at slide 3
  ([screenshot](screenshots/2026-12-10-search-match-slide.png)) and "Contracts!B1" opened the
  workbook with B1 selected ([screenshot](screenshots/2026-12-10-search-match-cell.png)).
- Tests: `GrepMatches.test.tsx` (each mode, the places and their labels, the list's buttons).

## Not verified
- On Windows, the Word preview and a PDF page from a match.

## Follow-ups
- Opening a Word file at a paragraph needs the Word preview to scroll to one.

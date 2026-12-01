# A Word table shown in two pieces joined into one (shipped)

Why: OfficeVal dev task 011 asks to make a table on page 3 read as one table. The document
(saved by WPS) draws it as two tables: the second floats beside a picture and its right edge is 4
twips off the first one's. The agent read it as a page-break problem, tightened spacing and set
rows not to break, and scored 0. The file also failed schema validation before any edit, because
WPS wraps its shapes in `mc:AlternateContent`.

## Shipped
- `edit_docx_structure`'s `join_tables` op (`tools/office/docx/_tables.py`): the table holding the
  given text and the one after it (empty paragraphs between are dropped) become one, keeping the
  first one's properties. Every row keeps its cells' edges on a grid holding both tables' columns;
  edges closer than 40 twips are one edge.
- `read_docx` says when a table follows another directly, in the text view and in the structure
  view (which also marks a floating table), and names `join_tables`.
- The schema check reads an `mc:AlternateContent` by its `mc:Fallback`, so a document whose
  shapes WPS or Word wraps that way can be edited at all.

## Checked
- On the task's own file, `join_tables` alone earns the checker's 5 of 5 with no penalty, and the
  LibreOffice render shows one table.
- Live on `opencode:deepseek-v4.1-flash`, 011: before 0 (and 0 with the op but the hint only in
  the structure view, which the agent never asked for); after 1.0, 5 of 5, no penalties. The agent
  read the hint in the text view and called `join_tables` once.

## Not verified
- The joined table opened in Word and WPS on Windows; the check here is LibreOffice's render.

## Follow-ups
- DeepSeek still leaks DSML markup into `use_tool` names (two failed calls in the passing run);
  see `docs/log/2026-11-30-pdf-running-text.md`.

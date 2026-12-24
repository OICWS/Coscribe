# Word and Excel text is read one way everywhere (shipped)

Why: row T7 of Batch 46. Search, Compare, the structure view, the last check before a reply, the
source check of a presentation and `check_edit` each walked a Word file or opened a workbook on
their own. Each missed something another one showed, and none said so.

## Shipped
- `coscribe_docx.walk` is the one walk through a Word story: content controls, custom XML,
  inserted text, tables in cells, text boxes, equations and the shown one of alternate texts, a
  merged cell once. Search, Compare, the structure view, the request check and the presentation
  source check use it (bugs 156, 170, 171, 208, 230, 260, 309).
- `coscribe_xlsx.open_workbook` is the one way to open a workbook. It keeps text as Excel shows it
  (`Box005F_R12`), print areas made by a formula, and the ranges of an advanced filter. A test
  fails when code opens a workbook another way (bugs 362, 379).
- The built-in calculator works with the shown text of a cell and stores a text result with its
  escapes: `=LEN(A1)` counted `_x000D_` as seven characters.
- Search, Compare, the request check and the presentation source check also read headers,
  footers and the notes a document refers to, with the way there: `inside: "footnote 2, paragraph
  1"`.
- `coscribe_docx.open_document` opens a Word file for reading and names what it shows and no reader
  turns into text: comments, charts, WordArt, form fields, and any element the reader does not know.
  Compare lists these under `not_compared`, list numbers too. Search marks such a file as partly
  searched, but not for list numbers: every numbered document would be marked. The structure view
  and the request check name the same things.
- A match inside a text box or an inner table says where: `inside: "table 1, row 2, column 1"`.
- What can't be read is named and the rest is still read: a chart sheet (bugs 182, 278), a
  document imported into a Word file, WordArt, charts and SmartArt in it, the unsearched end of a
  large file, also in the chat's search card (bug 257).
- Compare tells an empty text from an empty cell, and compares an array formula by its text and
  range (bugs 236, 294). `|` and line breaks inside a cell are written so that they can't pass
  for a new cell (bug 248).
- Only a field with the command `TOC` is a contents list (bug 301).
- `check_edit` follows every spelling of a sheet's link, finds a missing text result, and names
  the right cell when the file leaves addresses out (bugs 165, 177, 380).
- Old and new readers were compared on 465 Word and Excel files: every difference is text that
  was missing or run together before.

## Not verified
- Results in the real Word and Excel on Windows.

## Follow-ups
- The charts on a chart sheet are not compared, only named.
- Grep does not search `.docm` and `.xlsm`, as before.
- `chart_checks.py` in `coscribe-pptx` still opens its embedded workbook itself.

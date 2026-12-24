# A removal of private content is checked in the whole file (shipped)

Why: row T9 of Batch 46 (D6 of Batch 43). A file was cleaned on the page and still held the words
in its properties, a comment or a hidden sheet, or it had a checklist that named what was removed.

## Shipped
- `runtime_lg/removal_check.py`: when a request asks to take something private out (English or
  Chinese), the check at the end of the turn names the quoted words that the saved Word, Excel,
  PowerPoint and PDF files still hold, with their place.
- It also lists what the files hold out of sight: properties, comments and their authors, tracked
  changes, hidden text, sheets, rows, columns and slides, notes, picture descriptions, custom
  data, printed headers, the workbook behind a chart, pivot copies, files inside the file.
- A place that keeps the word hides no other: every text and attribute of the file that the page's
  text and that list don't already show is named with its part. In a PDF these are note authors,
  picture descriptions, field defaults and any other text outside the pages' drawing.
- A quoted place to clean, as in: from the sheet "Release", is not taken for a word to remove,
  nor is what follows "do not remove".
- The model is told that the file must not say what was removed.
- The code decides nothing about what is private. It shows the places once and the model
  compares them with the request.
- 16 related DocOps development tasks, old and new code: full passes are even (8 of 16, 8 of 15).
  The finished file of l3_003 no longer names the private details, in four of four runs.

## Not verified
- Requests in other languages than English and Chinese.

## Follow-ups
- l3_003 and l3_011 still fail as a whole: the first on wording or a page break, the second
  because the model keeps a column named `Internal Note` on a release sheet.
- Pictures and embedded files that are not Office files are listed by name, not read.
- An earlier version that a PDF saved in steps still carries is not looked at.

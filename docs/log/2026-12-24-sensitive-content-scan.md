# A removal of private content is checked in the whole file (shipped)

Why: row T9 of Batch 46 (D6 of Batch 43). A file was cleaned on the page and still held the words
in its properties, a comment or a hidden sheet, or it had a checklist that named what was removed.

## Shipped
- `runtime_lg/removal_check.py`: when a request asks to take something private out (English or
  Chinese), the check at the end of the turn names where the saved Word, Excel, PowerPoint and PDF
  files hold the words that the request quotes.
- It also lists what the files hold out of sight: properties, comments and their authors, tracked
  changes, hidden text, sheets, rows, columns and slides, notes, picture descriptions, custom
  data, printed headers, the workbook behind a chart, pivot copies, files inside the file.
  What a dialog of Word, Excel or PowerPoint stores is one table (`DIALOGS` in
  `removal_office.py`): dropdown choices, names, field titles and help, table descriptions, link
  tips, scenarios, the text and query of data connections. Link targets
  and what a PDF stamp draws are listed too.
- Every text in a part that the reader does not open (a drawing on a sheet, a chart, SmartArt, a
  layout) is listed unless it was read elsewhere, and so is everyone who signed a tracked change.
  In a PDF the same holds for field names, field looks and other texts the reader leaves out.
  A page that says the same words hides no such place. The texts that formulas
  last gave are listed too, and numbers of seven digits or more, since the reader gives only the formula. In 1,401 real files 71 get
  such lines, six at most.
- A place that keeps the word hides no other: every part of the file that stores it is named with
  its count, and a text or attribute that the page's text and that list don't show is quoted. In a
  PDF these are note authors, picture descriptions, field defaults, scripts, form data and any
  other text outside the pages' drawing.
- An attribute or text that reads like words (two words, an address, Chinese) is listed wherever it
  stands, unless its name is on a short list of what programs write, such as fonts and styles
  (`loose_words`). So are the words in the
  pattern of a number or of a numbered list, and saved numbers as long as a phone number.
- Every file of a turn is looked through, although the note shows only the last three. A text that
  Word keeps for older programs is listed when it differs from the one that is shown, and so is a
  paragraph that the reader left out.
- Text that a Word style hides, the caption of a control on a sheet, words in a number format and
  what a user wrote into an empty place of a slide layout are listed too.
- The note says that its list can be incomplete, and names what could not be read or decoded,
  such as the rows of a workbook past the reader's limit,
  also a file behind a password. The data and labels of an XFA form in a PDF are listed; no real
  file with one was at hand, so that is tested on made-up ones.
- It says of no quoted word that it has to go. Three reviews each found another sentence that a
  rule for this misread ("do not remove", "other than", the word before the verb), so the model,
  which has the request, decides.
- The model is told that the file must not say what was removed.
- The code decides nothing about what is private. It shows the places once and the model
  compares them with the request.
- 16 related DocOps development tasks, old and new code: full passes are even (8 of 16, 8 of 15),
  and 8 of 16 again with the final wording.
  The finished file of l3_003 no longer names the private details, in five of five runs.

## Not verified
- Requests in other languages than English and Chinese.

## Follow-ups
- l3_003 and l3_011 still fail as a whole: the first on wording or a page break, the second
  because the model keeps a column named `Internal Note` on a release sheet.
- Pictures are not read, and files inside an Office file that are not Office files are only listed.
- A name stored in a form that the scan does not know is not named.
- An earlier version that a PDF saved in steps still carries is not looked at.
- Names of shapes, styles and layouts are found only when the request quotes them: a program gives
  nearly all of them, and listing them would add thousands of lines to our real files.

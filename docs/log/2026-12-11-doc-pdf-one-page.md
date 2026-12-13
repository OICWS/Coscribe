# A Doc's PDF is set in document type, and CheckDocument counts a Doc's pages (shipped)

Why: a one-page memo written as a Doc exported from the desktop app as two PDF pages, with the
warning and the request on the second (#1326). The app printed the Doc at the editor's screen
size (16px text, 1.65 line spacing, 0.75em between blocks), about half again as tall as the Word
export of the same Doc, and nothing could count a Doc's pages, so "one page" was never measured.

## Shipped
- `frontend/src/index.css`: the print rules for `#doc-print-root` set the paper in the Word
  export's type, and give no block more height than Word does: 11pt text at 1.3 lines, 4pt
  between blocks, a title at 22pt and 16/13/11.5pt headings with Word's space above them, table
  cells and callouts as tight as Word's, a chart 3.1in high. The editor on screen is unchanged. `lib/docExport.ts`: the browser's print dialog
  gets the same rules.
- `tools/_check_document.py`: CheckDocument takes a Doc (a `.md` file marked `coscribe: doc`),
  lays out its Word export with the office program and returns its findings and `pages`; every
  laid-out file now returns `pages`. A Doc with pictures, code blocks, HTML, link definitions or
  line breaks inside a paragraph, at any depth (inside a quote or a list too), is not counted, and
  says so: the export writes a picture as a one-line note, runs a code block's lines and a
  paragraph's broken lines together, and drops HTML and link definitions. Nor is a Doc whose Word
  file holds fewer headings, list items or table rows than the editor shows (a heading underlined
  with `===`, a `####` heading), nor one with lists or quotes nested more than two deep: the export
  writes a nested item or quote at the first level, and a third indent in the PDF would narrow its
  column below Word's. Other Markdown is still refused.
- `tools/office/doc/export.py`: a Doc's list written with `+` bullets or `1)` numbers stays a list
  in its Word export, and so does a table or a chart's data written without outer pipes; the Word
  subset read only `-`, `*`, `1.` and piped rows, so these came out as one paragraph (a chart as
  its title over a paragraph).
- `builtin_skills/doc/SKILL.md`: a page count is measured with CheckDocument before the model
  says a Doc fits a page, and said to be unchecked when it could not be.
- Tests: `tests/test_check_document.py` (the memo Doc laid out as its export, its pages counted;
  one page in real LibreOffice), and a Playwright spec in `frontend/tests/e2e/doc-editor.spec.ts`
  that exports the memo (`office-agent/tests/fixtures/memo-doc.md`) through the PDF menu and expects one A4 page.
  `tests/fixtures/full-page-doc.md` holds a title, headings, a table, a list, a callout and
  paragraphs that fill exactly one Word page (one more line makes two, in real LibreOffice); the
  spec prints it on one page.

## Not verified
- The desktop app on Windows: the spec prints with Playwright's Chromium in place of Electron's
  `printToPDF` (same engine, same A4 and 0.7in margins).
- That the PDF never takes more pages than the Word export for every Doc: no block is taller in
  the PDF than in Word and its text column is wider, which the full-page Doc tests at the limit;
  a font other than Calibri in Word could still set lines differently.

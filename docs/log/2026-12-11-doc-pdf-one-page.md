# A Doc's PDF is set in document type, and CheckDocument counts a Doc's pages (shipped)

Why: a one-page memo written as a Doc exported from the desktop app as two PDF pages, with the
warning and the request on the second (#1326). The app printed the Doc at the editor's screen
size (16px text, 1.65 line spacing, 0.75em between blocks), about half again as tall as the Word
export of the same Doc, and nothing could count a Doc's pages, so "one page" was never measured.

## Shipped
- `frontend/src/index.css`: the print rules for `#doc-print-root` set the paper in the Word
  export's type: 11pt text at 1.35 lines, 18/14/12pt headings, smaller gaps between blocks and
  table cells. The editor on screen is unchanged. `lib/docExport.ts`: the browser's print dialog
  gets the same rules.
- `tools/_check_document.py`: CheckDocument takes a Doc (a `.md` file marked `coscribe: doc`),
  lays out its Word export with the office program and returns its findings and `pages`; every
  laid-out file now returns `pages`. A Doc with pictures, code blocks, HTML, link definitions or
  line breaks inside a paragraph, at any depth (inside a quote or a list too), is not counted, and
  says so: the export writes a picture as a one-line note, runs a code block's lines and a
  paragraph's broken lines together, and drops HTML and link definitions. Nor is a Doc whose Word
  file holds fewer headings, list items or table rows than the editor shows (a heading underlined
  with `===`, a `####` heading). Other Markdown is still refused.
- `tools/office/doc/export.py`: a Doc's list written with `+` bullets or `1)` numbers stays a list
  in its Word export, and so does a table or a chart's data written without outer pipes; the Word
  subset read only `-`, `*`, `1.` and piped rows, so these came out as one paragraph (a chart as
  its title over a paragraph).
- `builtin_skills/doc/SKILL.md`: a page count is measured with CheckDocument before the model
  says a Doc fits a page, and said to be unchecked when it could not be.
- Tests: `tests/test_check_document.py` (the memo Doc laid out as its export, its pages counted;
  one page in real LibreOffice), and a Playwright spec in `frontend/tests/e2e/doc-editor.spec.ts`
  that exports the memo (`office-agent/tests/fixtures/memo-doc.md`) through the PDF menu and expects one A4 page.

## Not verified
- The desktop app on Windows: the spec prints with Playwright's Chromium in place of Electron's
  `printToPDF` (same engine, same A4 and 0.7in margins).
- That the PDF never takes more pages than the Word export for every Doc: the PDF has wider
  margins and the same type, which holds for the memo, not proved for all content.

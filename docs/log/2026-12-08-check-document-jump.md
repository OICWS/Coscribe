# A CheckDocument finding opens the file at its page, slide or cell (shipped)

Why: #1291 part 3. CheckDocument's findings showed in the chat as the raw result's lines, and the
person had to find the page, slide or cell a finding names by hand.

## Shipped
- An opened CheckDocument call lists its findings (`chatlog/CheckFindings.tsx`, read by
  `chatlog/findingsReport.ts`): a dot for an error or a warning, the place, the problem, its evidence and
  fix, the checks that ran, and each check that did not run and why, so it never reads as a pass.
- The place is a button: it opens the file in its panel at that place. A Word file scrolls to the
  page, a deck selects the slide, a workbook shows the sheet and selects and scrolls to the cell (a
  range opens at its first cell). A finding about the file as a whole (fonts, media, comments) has
  no button; a PDF, which no panel shows, opens in its program.
- `ViewFile` takes the place as a second argument (`FilePlace` in `lib/viewers.ts`), and the viewer
  panel passes it on, in a detached window too. A place opens once per click, so a file laid out
  again after an edit stays where the person is.
- The frontend shell was at its line budget (33,000), so the tool rows' argument and result
  lines moved from `lib/toolFields.ts` into the chat log, which alone uses them
  (`chatlog/toolFieldLines.ts`, its test beside it).

Checked live with DeepSeek in the app: a workbook with `#DIV/0!` at `Data!B4` and `Data!C40`, a deck
with text off slide 3 and a Word file whose last page is short; each click opened the panel at that
place (`screenshots/2026-12-08-check-document-jump.png`).

## Not verified
- On Windows and in a detached viewer window.

## Follow-ups
- The page check treats the first body line of a page as a header when most pages start with a
  line of the same shape ("Line 27 of ...", digits aside), because that line lies in the top 12%
  band: a page holding only such a line is reported empty. Seen with a generated test file.
- #1291 part 4: ReviewWork's report in the same shape.

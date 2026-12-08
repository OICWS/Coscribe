# CheckDocument checks a workbook cell by cell and a Word file's leftover review (shipped)

Why: #1291 part 2. CheckDocument (part 1) checked a Word or Excel file only by its laid-out pages;
the cell findings the Excel write tools report, formula errors, and tracked changes or comments
left in a Word file were not part of it.

## Shipped
- A workbook (`.xlsx`, `.xlsm`) is computed on a copy, so the file is never written, then checked
  on every sheet (`office/xlsx/check.py`): a formula that shows an error (`where` sheet and cell,
  the formula as evidence), and the checks the write tools already ran on the sheets they wrote:
  a number shown as `###`, text cut off, a typed number among formulas, a chart over cells or over
  another chart. Formulas the engine cannot compute are listed under `not_checked`; without the
  engine the sheets are checked with the values last saved, and that is said.
- `findings.py` now builds each finding as a record (`Found`) and the write tools' lines from it,
  word for word as before.
- A Word file's tracked changes and open comments left in are warnings, with up to three examples
  and where they are (`office/docx/check.py`).

## Not verified
- With a real model; on Windows.

## Follow-ups
- #1291 part 3: a finding opens the preview at its page, slide or cell. Part 4: ReviewWork's report
  in the same shape.

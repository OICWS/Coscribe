# Measure what the edit check cannot see (shipped)

Why: on `main` at 27ee0f92 the Excel comparison called 12 of 12 unrequested changes clean and the
Word comparison 4 of 7 (#1341, batch 43). Closing the gaps needs a list of them that cannot grow.

## Shipped
- `tests/test_edit_check_mutations.py` changes each element, attribute and part of an Office file
  or PDF once and asks the comparison of that format whether it reports the change. The 16 misses
  above and Bug 66 (#1609) are named cases in it.
- `tests/fixtures/edit_check_gaps.json` lists what goes unreported: 495 of 827 changes in Word, 286
  of 503 in Excel, 35 of 139 in PDF and 1 of 1004 in PowerPoint (the modified date, on purpose).
  A new gap fails the test, and so does a listed one that is now reported.
- `edit_check_gaps` in `quality/budgets.json` limits the total, so only the maintainer can raise it.
- First look at PDF: attachments, the action a file runs when it opens, tags, language, viewer
  settings and page transitions can change unreported.

## Not verified
- One mutation per kind of element, in one synthetic file per format. A change that depends on
  where the element stands, or on parts these files lack (pivot tables, slicers, form controls),
  is not measured.

## Follow-ups
- Batch 43 A2 (Excel), A3 (Word) and A4 (PDF) in #1341 close the gaps.

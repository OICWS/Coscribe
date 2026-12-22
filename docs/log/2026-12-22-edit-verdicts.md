# Tell a wrong edit from collateral damage (shipped)

Scoring for #1510, batch 43 item D1. No model calls, nothing under `src/` or `packages/`.

## Shipped

- The 12 own edit tasks now say separately whether the request was carried out and whether the
  rest was kept, as the real-file tasks do. Both suites get one `verdict` per file
  (`office-agent/evals/README.md`, "Was the edit right, and was the rest kept").
- Two requests in the own PowerPoint tasks had no check: the badge colour in 11 and the new look
  in 07 and 15. An answer that skipped them passed.
- PowerPoint preservation no longer counts what an ordinary save changes. Opening and saving a
  deck with python-pptx, with no edit, was scored as up to 21 collateral changes on the ten
  PowerPoint development files and 15 on own task 11. That would have favoured Coscribe over the
  baselines, which edit with that library. Now all of them score zero, and so do the Word files.
- The slide that own task 07 asks for is no longer collateral. Rebuilding the slides of task 15 is
  allowed as long as every clause and the chart numbers survive and no new figure appears.
- A replaced title (the finding on #1699) is reported as the missing title, and a deleted slide as
  a loss. Both used to end as an unverified comparison with no reason.

- The first runs of the other tools showed three more false losses in Word files, all gone: the
  bookmarks and the `toc` styles a new table of contents needs, the insertion mark Word puts on the
  paragraph before a tracked new one, and new paragraph IDs in a header or footer.
- Own task 07 asks for a dark green deck, so new colours are allowed wherever they are set: the
  theme, the master and the text that has to stay readable. Adding, moving or resizing shapes
  still counts as damage.
- A workbook that was saved again through LibreOffice still counts as damaged, on purpose. That
  save cuts the cells off the theme font and sets a paper size, margins and row heights nobody
  asked for.

## Checked

- `tests/test_evals_verdict.py`: a correct, an unchanged, a wrong-target and a damaging answer for
  each of the 12 tasks get the four different verdicts.
- The twelve [batch 40 verdicts](2026-12-19-fidelity-controls.md) hold on two passes, each with the
  matching new verdict.

## Not verified

- The comparison engines behind the Excel and Word scores miss some changes (batch 43, A2 and A3).
  Scores made before those land are to be computed again with `--check-only`.

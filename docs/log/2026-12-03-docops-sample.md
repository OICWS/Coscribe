# DocOps: 30 more dev tasks, and outputs graded under the name the instruction gives (shipped)

Why: to find the next tool or prompt gaps after the 10-task trial
(`docs/log/2026-12-02-docops-runner.md`), with a sample instead of all 106 dev tasks to save quota.

## Shipped
- `evals/external_docops.py`: in 38 of the 210 tasks, nearly all of level 4, the instruction's
  "Required Outputs" names the files one way and the checks open another
  (`capa_audit_tracker.xlsx` against `..._tracker.xlsx`). A run that did as asked failed every
  check on a missing file. The grader now pairs the two lists by extension, in order, and copies
  the file the instruction named to the name the checks open.
- Run on 2026-12-03, `opencode:deepseek-v4.1-flash`, reasoning effort low, code at `1dd1166`:
  30 dev tasks drawn with `random.Random(1203)` from the 96 the trial had not run, about $1.
  Graded with the fix above: **13 of 30 pass** (12 before it; only level 4 changed).
  - Pass: excel_003, excel_004, excel_011, excel_012, excel_013, pdf_011, ppt_002, ppt_006,
    ppt_010, word_011, wordc_001, excelxr_003, l4_043.
  - Fail, checks passed: pdf_003 0/1, pdf_008 0/1, word_006 0/1, wordxr_001 0/1, pptwf_005 0/1,
    l3_012 4/6, l3_021 5/6, l3_026 3/7, l4_047 1/5, l4_059 2/4, l4_065 2/4, l4_066 1/4,
    l4_074 1/5, l4_076 1/5, l4_077 2/6, l4_079 4/5, l4_080 3/5.
- With the trial: 21 of 40 dev tasks pass.

## What the failures are
- Level 4 (9 of 10 fail): the checks want sheet names, headings and formulas the instruction never
  states (a sheet "Budget Summary", "Action Summary"). Not a gap a tool can close.
- l3_026, like l3_022 in the trial: a small capitalised line above the title slide's title, which
  the checks read as the title. Left to the work on the slide engine.
- pdf_003 highlighted with PDF highlight annotations; the check looks for coloured rectangles in
  the page. word_006 renumbered the sections it moved; the check wants the old numbers.

## Not verified
- The other 66 dev tasks and the 104 held-out tasks.

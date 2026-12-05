# WordEval joins the external benchmarks (runner shipped, grading on Windows to follow)

Why: OfficeVal, SpreadsheetBench and DocOps have few Word tasks, and their remaining failures are
mostly pictures or checker quirks. WordEval (Microsoft, NeurIPS 2026; code MIT, data
CDLA-Permissive-2.0) has 642 Word edits graded by Word itself.

## Shipped
- `evals/external_wordeval.py`: runs a case with its input document and instruction and keeps
  the agent's `pred.docx`; `collect` lays a run out as the benchmark's submission folder. The
  grading needs desktop Word on Windows, so it is the benchmark's own script, run there.
- `evals/external_splits.json`: 324 dev and 318 held cases, half of each track; the three cases
  read while building the runner are in dev.
- Agent side of a 35-case dev trial (30 atomic, 5 compositional) on 2026-12-04,
  `opencode:deepseek-v4.1-flash`, effort low: all 35 saved a `pred.docx`. Not graded yet.

## Not verified
- The grading itself, which waits for a Windows machine with Word.

# SpreadsheetBench: the nine known dev failures rerun on main, and graders given absolute paths (shipped)

Why: a rerun of the dev failures left after `docs/log/2026-11-28-spreadsheetbench-all-dev.md`,
to find a tool or prompt gap worth fixing. Regrading it by hand with a relative `--out` scored
every task 0 with the checker's "File not exist": the checker runs in the grader's folder.

## Shipped
- `evals/external.py`: both benchmarks' graders and task loaders resolve their paths, so a
  relative `--data`, `--grader` or `--out` grades as an absolute one does.
- Rerun on `deepseek-flash`, nine tasks, about $0.2: 43436, 51289, 43657 and 402-43 pass. The five
  that fail give an answer a person would accept and differ from the reference in its quirks:
  - 51680 keeps the headers' stray spaces ("Green , Red Purple"); the agent trimmed them.
  - 54667 shows 0:00 where both names are blank; the agent shows blank.
  - 524-31 leaves an unmatched vendor blank; the agent wrote "Uncategorized".
  - 486-17 expects what the macro's literal run leaves in three text rows.
  - 45738 differs in one of 480 cells, where the reference's YEARFRAC test and the agent's
    DATEDIF test disagree on a month end.
  None of them is a gap in a tool or the prompt, so nothing was tuned for them.

## Not verified
- The held-out tasks, which stay unrun until the final pass.

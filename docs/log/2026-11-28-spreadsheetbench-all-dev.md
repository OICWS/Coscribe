# SpreadsheetBench: all 100 dev tasks run, and the brief says the cells are checked (shipped)

Why: after the first 40 dev tasks (`docs/log/2026-11-28-spreadsheetbench-dev-baseline.md`), the
other 60 had not been run. One of the new failures wrote a macro's VBA code into the answer cells
instead of the result the macro would give.

## Shipped
- `evals/external.py`: the SpreadsheetBench brief adds that the cells are what is checked, so
  where the instruction asks for a macro, VBA or a formula's effect the workbook must show the
  result. The benchmark's own inference prompt asks for code whose run produces the answer
  workbook, so this matches its protocol.
- Dev scores on `deepseek-flash`, about $0.014 a task:
  - Tasks 1 to 40: 34 of 40.
  - Tasks 41 to 70: 26 of 30. Three of the four failures stopped mid-task without a word; with
    the turn-end note for that (`docs/log/2026-11-28-silent-turn-end.md`) all three passed.
  - Tasks 71 to 100: 25 of 30. With the new brief, 97-36 (VBA code in the cells) and 382-10 (a
    0 left where the answer is blank) passed on a rerun. 486-17 and 524-31 expect what the
    macro's literal run leaves in odd rows; 402-43 duplicates rows incorrectly.
  - With both fixes, about 90 of 100.

## Not verified
- A single clean pass over all 100 dev tasks with both fixes; the numbers above add reruns of
  the failed tasks to the earlier passes.
- The held-out tasks, which stay unrun until the final pass.

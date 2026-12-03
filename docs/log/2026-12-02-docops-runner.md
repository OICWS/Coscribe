# DocOps joins the external benchmarks as a third dev set (shipped)

Why: OfficeVal's and SpreadsheetBench's dev failures left are picture work, owned elsewhere, or
reference quirks, so a new set of Word, Excel, PowerPoint and PDF tasks was needed to find gaps.

## Shipped
- `evals/external_docops.py`: runs a DocOps task in the workspace and grades it with the task's
  own pytest checks, pointed at the workspace instead of the container's `/root/`. A task passes
  only when every check passes; a check that cannot be imported leaves the task ungraded.
- `evals/external_splits.json`: 106 dev and 104 held tasks, drawn by level.
- Trial on `deepseek-flash`, ten dev tasks, about $0.3: eight pass. The two that fail:
  - `excelc_003` wrote "slipped two weeks", and the check wants one of the words delay, backlog or
    lead time.
  - `l3_022` put a small heading above the title on the title slide and broke the title over two
    lines; the check reads the topmost text's first line as the title.

## Not verified
- The other 96 dev tasks and the held-out tasks.

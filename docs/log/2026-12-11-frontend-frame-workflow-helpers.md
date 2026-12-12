# The workflow feature's own helpers move out of the frontend frame (shipped)

Why: the frontend frame (the frontend outside its feature folders) was at 32788 of its 33000-line
budget (`quality/budgets.json` `frontend_shell_lines`), so almost any frontend change needed a
`Loosened:` approval. The maintainer chose to slim the frame rather than raise the budget (#1340).

## Shipped
- 13 helpers that only the workflow feature uses moved from `frontend/src/lib/` into
  `frontend/src/components/workflow/`, with their tests: `calledRun`, `dataFlow`,
  `failureWords`, `inputKinds`, `memoryWords`, `pauseWords`, `plainOutline`, `plainSteps`,
  `quickEdit`, `runArms`, `runResult`, `taskView`, `workflowRunMap` (and `parallelSteps.test.ts`).
- The task page's simple view (`ScheduledTaskSimple.tsx`) and its memory section
  (`TaskMemorySection.tsx`) moved there too; `ScheduledTaskDetail.tsx` takes them from the
  feature's `index.ts`.
- Only import paths changed. The frame went from 32788 to 30629 lines (2371 below the budget);
  the workflow feature from 9577 to 11738 (budget 20000). No budget or baseline number changed.

## Not verified
- The desktop app on Windows: nothing platform-specific changed, and the build, unit tests and
  `check.sh --fast` pass.

## Follow-ups
- The next moves and why they wait on the maintainer: `docs/plan.md` ("The frontend frame's room").

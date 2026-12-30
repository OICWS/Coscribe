# Eval results split a deck's run at its first build (shipped)

Why: most of a deck's time and input came after its first successful build (#1341, PR #1781),
and there was no record of that split or of the first deck to judge the later rounds against.

## Shipped
- `evals.run` writes `phases` in each task's `result.json` (seconds, model calls, input and output
  tokens up to the first successful `BuildPresentation` and after it) and copies that first deck to
  `first-build.pptx` beside the task's results.

## Not verified
- No new model run: the recorder is tested with scripted events.

## Follow-ups
- none

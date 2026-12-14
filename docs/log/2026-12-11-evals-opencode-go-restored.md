# The OpenCode Go route for evals is back (shipped)

Why: #1339 removed it on the belief that the route imitated OpenCode's client. It did not: the
runner sent its own `User-Agent: coscribe-evals/1` and its own `coscribe-eval-<id>` session
header, and most eval runs from 2026-11-29 to 12-07 went through it on the maintainer's
OpenCode Go allowance. The maintainer decided (2026-12-11) to keep using it.

## Shipped
- A revert of #1339: `evals/run.py` offers the `opencode:` model prefix again
  (`--model opencode:deepseek-v4.1-flash`, key `OPENCODE_GO_API_KEY` or `OPENCODE_GO_API`), with
  `tests/test_evals_providers.py`, the README paragraph and the `docs/plan.md` line.
- `evals/AGENTS.md`: the "Tried and rejected" entry on OpenCode Go is gone, since it was wrong.

## Not verified
- No live eval run: the route is the code that ran from 11-29 to 12-07, restored as it was.

## Follow-ups
- None.

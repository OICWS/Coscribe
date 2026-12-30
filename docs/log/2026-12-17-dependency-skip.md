# Executors skip queue items whose dependency has not merged; the planner merges on accept (shipped)

Why: in continuous mode Codex sat idle until the PR its next item depended on was merged, and an
hourly merge sweep made that wait up to an hour per PR (maintainer, 2026-12-17).

## Shipped
- `docs/workflow.md` "Scope, verification and stopping" rule 8: every batch item carries
  `Depends on:`; an executor skips an item whose dependency is not on `main`, does the
  independent ones, comes back later, and never builds on another unmerged branch.
- `docs/workflow.md` "Review and merge" rule 5: the planner merges each accepted non-frontend
  batch PR as soon as CI is green and Codex's review of the head is clean, following the PR's
  GitHub activity instead of a timed sweep.

## Not verified
- How much idle time this removes; to be seen over the next batch.

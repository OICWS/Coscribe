# Codex may stack a batch item on its own unmerged PR (shipped)

Why: the maintainer wants Codex to run a whole batch in continuous mode. Waiting for each base
PR to merge before its dependent item stalled the batch (#1341 "Decided", 2026-12-18 night).

## Shipped
- `docs/workflow.md` rule 8: when an item's dependency is Codex's own open PR from the same
  batch, Codex may branch off it and continue, syncs with `main` after the base merges, and
  never merges its own PR. Anyone else's unmerged branch is still off limits.
- `docs/workflow.md` "Merge": while a batch runs, the merger checks open PRs on its own instead
  of waiting to be asked for each merge.
- `office-agent/CLAUDE.md`: the "instead of stacking PRs" line points to that exception.
- `docs/workflow.md` (2026-12-19): dots merges batch PRs and Duet merges the rest, bug-fix PRs
  from #1609 included; Codex ends its session once only outside approval or merges remain.

## Not verified
- Nothing to run; a documentation change.

## Follow-ups
- None.

# Duet merges accepted PRs by a checklist; the planner keeps the ones that need its checks (shipped)

Why: batch PRs waited on the planner to merge them while Codex idled; the maintainer handed
merging, not batch planning, to Duet (2026-12-17).

## Shipped
- Decision 0080 (changes 0078): Duet is the merger, never of its own PRs; frontend PRs and PRs
  that need a real key, a browser or a live client check stay with the planner.
- `docs/workflow.md`: a Merger role, the "Today" line, and a merge checklist under "Review and
  merge" rule 5 (whose merge, checks, Codex review of the head, threads, scope, several PRs
  together, squash merge, one `[Duet]` comment on failure).
- `office-agent/CLAUDE.md`: only the merger named in `docs/workflow.md` merges, never its own PR.

## Not verified
- Duet working through the checklist on a real batch; the first merges will show it.

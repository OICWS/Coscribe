# The merger turns on auto-merge after reading the diff (shipped)

Why: an accepted PR waited 30 to 90 minutes after green CI for the merger to merge it by hand. Since
#1598 every code PR needs Codex's clean review of its head to pass a required check, so auto-merge
can no longer merge an unreviewed PR. The maintainer chose to allow it (2026-12-18).

## Shipped
- Decision 0085 (changes 0006, 0007, 0078): only whoever merges turns on auto-merge, after reading
  the diff; executors never do.
- `docs/workflow.md` merge checklist item 7: turn on auto-merge for the read head instead of waiting
  for CI; PRs on the E2E paths get no auto-merge and merge directly once E2E passes; a later push gets its diff read again.
- `office-agent/CLAUDE.md` and `docs/start-guide.md` say the same.

## Not verified
- The repository setting "Allow auto-merge" is the maintainer's to switch on (this session's
  GitHub access cannot change repository settings); `gh pr merge --auto` fails until it is on.
- The first merges with auto-merge will show whether `independent-review` holds a PR until Codex's
  review lands, as #1598's tests say.

# One agent merges, and a `hold` label blocks a merge (shipped)

Why: Duet was merging PRs while dots was still finding problems in them, and nothing stopped the
merge. The maintainer chose one merger and a label that blocks (2026-12-22, decision 0089).

## Shipped
- `docs/workflow.md`: Duet is the only merger; roles name agents, not their sessions; "Stopping a merge" says who
  places and removes a `hold`; PRs merge one at a time, tested on the latest `main`; the planner
  splits work by component. `AGENTS.md`, `office-agent/CLAUDE.md` and `docs/start-guide.md` follow.
- `.github/workflows/pr-text.yml`: the required `independent-review` job fails while the PR has the
  `hold` label, so no ruleset change was needed. Adding or removing the label runs it again.

## Not verified
- A hold placed in the seconds before a merge can lose the race with the check, so the merger reads
  the labels once more right before merging.

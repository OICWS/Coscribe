# The merge candidate tests a group of pull requests once (shipped)

Why: several agents' PRs were tested again each time one of them merged. Collins asked for fewer
reruns (2026-12-22). A full round costs up to about an hour of runner time.

## Shipped
- `Merge candidate` tests all the PRs it is given together and reports `full-checks` to each.
  `separately=true` tests after each PR, to find the one that breaks a group.
- The run's summary lists `main`'s tree after each merge, which the merger compares.

## Considered and not done
- An index of decisions built from the files: of 2,346 pairs of the 69 open PRs that could be compared,
  2 conflict, both in `office-agent/frontend/AGENTS.md`, none in the index or `docs/workflow.md`.

## Not verified
- A grouped run on GitHub: the workflow runs only from `main`.

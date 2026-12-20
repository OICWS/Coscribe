# 0078: The planner merges frontend pull requests after the batch hand-over

Status: accepted (2026-12-16, maintainer). Changes 0070 (who merges frontend PRs). Changed by 0080 (Duet merges the PRs that need no planner check). Auto-merge changed by 0085. Superseded by 0087 (the 2026-12-19 roles).

## Context
0070 left frontend PRs for the maintainer to merge. The maintainer now looks at a Codex batch's
frontend PRs before passing the batch's results to the planner, so waiting for a separate merge
reply on each one only slowed the batches down.

## Decision
The maintainer's hand-over of a batch's results is the approval of that batch's frontend PRs. The
planner merges an accepted frontend PR (clean Codex review of the head commit, green CI including
E2E, screenshots in the description) in order, like any other accepted PR. Executors still never
merge, and nobody pushes to `main` or enables auto-merge. The rules are in `docs/workflow.md`.

## Consequences
- In 0070, "the maintainer merges it" for a frontend PR no longer holds; the maintainer reviews
  instead, before the hand-over.
- A frontend PR outside a relayed batch (one the maintainer has not looked at) still waits for the
  maintainer's word.

Retired wording: "merges frontend PRs, and is the only", "is merged by the maintainer and shows screenshots"

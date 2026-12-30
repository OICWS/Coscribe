# 0085: The merger turns on auto-merge after reading the diff

Status: accepted (2026-12-18, maintainer). Changes 0006, 0007 and 0078 (no session enables auto-merge). When E2E runs is changed by 0092.

## Context
An accepted PR waited 30 to 90 minutes after its CI went green, because the merger merged by hand
once it saw the green run (measured on 40 merged PRs, 2026-12-17). Auto-merge was off because it
could merge a PR nobody had reviewed. Since #1598, `PR text / independent-review` is a required
check that passes only with Codex's clean review of the head of every code PR, so a required check
now stands for the review.

## Decision
The repository allows auto-merge. Only whoever merges a PR under `docs/workflow.md` turns it on,
after reading the diff and the rest of the merge checklist except the CI results, for the head it
read. GitHub squashes the PR once every required check passes. Executors never turn it on.

## Consequences
- The merger no longer waits for CI before merging an accepted PR.
- A push after auto-merge was turned on keeps it on; the new head still needs Codex's clean
  review, and the merger reads the new diff and turns auto-merge off if it leaves the done-when.
- E2E is not a required check, so a PR on the E2E paths gets no auto-merge: the merger merges it
  directly once E2E passes on its head, and a later push cannot slip past a pending E2E run.

Retired wording: "Never enable auto-merge or push to `main`.", "nobody enables auto-merge or pushes to `main`", "Nobody pushes to `main` or enables auto-merge."

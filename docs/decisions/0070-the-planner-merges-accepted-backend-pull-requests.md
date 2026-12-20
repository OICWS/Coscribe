# 0070: The planner merges accepted backend pull requests

Status: accepted (2026-12-11, maintainer). Narrows 0006; changed by 0071 (status comments, task-card difficulty); frontend merges changed by 0078. Superseded by 0087 (the 2026-12-19 roles).

## Context
0006 wrote "the maintainer merges; sessions never merge". On 2026-12-11 the maintainer split the
roles: a planner assigns and accepts, executors do the work, and the maintainer should not be the
bottleneck for every merge.

## Decision
An executor never merges. A PR that passes acceptance (CI green, clean Codex review of the head
commit) is merged by the planner, in order, unless it touches `office-agent/frontend/src/`; then
the maintainer merges it. Nobody pushes to `main` or enables auto-merge. The rules are in
`docs/workflow.md`.

## Consequences
- "The maintainer merges" in 0006 holds only for frontend PRs and the limits of 0009.
- Merging stays a written rule GitHub cannot enforce (the same identity does all of it).

Retired wording: "Never merge a PR or push to `main`: the maintainer merges.", "The maintainer decides splits of work and merges.", "Sessions never merge,"

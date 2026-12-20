# 0080: Duet merges accepted pull requests that need no planner check

Status: accepted (2026-12-17, maintainer). Changes 0078 (who merges). Changed by 0081 (what it leaves to the planner goes to the overseer). Superseded by 0087 (the 2026-12-19 roles).

## Context
Batch PRs waited for the planner to accept and merge them, and Codex sat idle in continuous mode
while its next item depended on an unmerged PR. The acceptance of most PRs is mechanical (green
checks, a clean Codex review of the head commit, every review thread answered, a diff inside the
issue's done-when), so a second session can do it. Planning batches still needs the maintainer's
earlier decisions, which only the planner holds, so it stays with the planner.

## Decision
Duet is also the merger: it accepts and merges PRs by the merge checklist in `docs/workflow.md`
("Review and merge"). It never merges its own PR, and it leaves to the planner every PR that
changes `office-agent/frontend/src/` (screenshots, E2E and the maintainer's look) and every PR
whose queue item or issue asks for a planner check (a real model key, a browser, a live client
check). The planner merges only those, and keeps planning batches.

## Consequences
- In 0078, "Executors still never merge" no longer holds for Duet; the frontend part of 0078
  stands.
- Two sessions merge, so each PR has exactly one merger: the checklist says which.

Retired wording: "Executor**: claims issues and does the work. Never merges.", "An executor never merges;"

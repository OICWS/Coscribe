# 0087: The 2026-12-19 roles replace Duet as planner and merger

Status: accepted (2026-12-19, maintainer; recorded in #1341 "Decided" and #1660). Supersedes 0070, 0078, 0080 and 0081 (who plans and who merges).

## Context
0070 and 0078 had the planner merge accepted PRs; 0080 made Duet the merger and 0081 gave Duet
the planner role with the coordinator session as overseer. On 2026-12-19 the maintainer assigned
the roles again (#1341, "Decided", two entries of that date). #1660 wrote them into
`docs/workflow.md` and `docs/start-guide.md`, but no record superseded the earlier ones, so they
still read as current.

## Decision
The roles are those of the table in `docs/workflow.md` ("Roles"):
- Collins keeps final say on direction, batches, exceptions and releases.
- Coscribe Dev Planner writes batches and their handoff prompts with Collins's approval and
  records confirmed decisions in #1341. It has no standing authority to merge, spend or publish.
- Coscribe Main Dev implements the confirmed batch, one PR per item.
- dots forwards only the approved Planner handoff, unchanged, and never directs Codex. It checks
  and merges eligible batch PRs under the merge checklist, takes the current-head screenshots
  for Collins, and records confirmed defects with a proposed fix in #1609.
- Fix implements those defects. Quality, replacing Duet, independently accepts and merges Bug
  PRs that carry `Fixes bug N in #1609` and a regression on the reported sample.
- Collins names the reviewer for any other PR, and a replacement when a reviewer cannot serve.
  Nobody accepts or merges their own PR.

## Consequences
- "The planner merges" (0070, 0078) and Duet's merger and planner roles (0080, 0081) no longer
  hold; earlier assignments to Duet or the overseer are history.
- 0085 still holds: whoever merges a PR under `docs/workflow.md` turns on its auto-merge.
- An owner label names who did the work and grants no rights.

Retired wording: "Duet holds the planner role", "Duet is also the merger", "says merges it: the planner"

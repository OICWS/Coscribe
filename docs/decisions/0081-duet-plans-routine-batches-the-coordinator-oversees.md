# 0081: Duet plans routine batches; the coordinator session oversees

Status: accepted (2026-12-17, maintainer). Changes 0080 (who merges what it left to the planner). Superseded by 0087 (the 2026-12-19 roles).

## Context
The coordinator session (Claude) planned every batch, triaged dots's reports and accepted the
results, and its usage quota ran short. The plan, its decisions and each issue's next task live on
GitHub (#1341 and the issues), so another Claude session can plan routine batches from them.

## Decision
Duet holds the planner role for routine work: it plans batches into #1341 ("Planning a batch" in
`docs/workflow.md`), triages new issues and dots's reports, and merges as the merger. The
coordinator session becomes the overseer: the maintainer calls it once a day for a direction
check; it accepts a release, runs what needs a real model key or a browser, and merges what the
merge checklist leaves to it (Duet's own PRs, frontend PRs, PRs needing its checks). Anything the
"Decided" list of #1341 does not settle waits with `needs-maintainer`. dots still reports only in
its issues and never addresses an executor.

## Consequences
- The checklist's exceptions now go to the overseer, not the planner.
- Duet plans and also executes; its own PRs are merged by the overseer, so no session accepts its
  own work.

Retired wording: "the planner is the coordinator session (Claude)", "Leave the PR to the planner when it is your own"

# 0110: Merging does not wait for `main`'s own run

Status: accepted (2027-01-01, maintainer). Extends 0092.

## Context
Of 75 PRs merged from 2026-12-28 to 31, half took over 3 hours from the last push to the merge. The
longest part, a median of 109 minutes, was a PR with green checks waiting for its merge candidate.
Runners were free: no job waited over 2 minutes. After each group the merger waited 22 to 40 minutes
for the full Linux run on `main`, so a round took an hour, for 1.3 PRs on average. Since 2026-12-22
about 195 of those runs passed and 1 failed, on a real break that the selected tests had missed.
Of 67 merge candidates 11 had a failed attempt, and 5 of those passed when simply run again.

## Decision
- The merger starts the next group right after the last one merged. `main`'s run still tests
  everything after every merge, each in its own concurrency group so that none replaces another.
- The `Main gate` workflow records each commit of `main` whose run has not finished, and the run, as
  commit statuses on GitHub, and follows them until they are settled. Before every dispatch and merge
  the merger runs `scripts/main_gate.py`, which reads those records and the runs themselves, also
  after a restart. It writes nothing: the merger's GitHub access may not allow that. Unfinished runs
  hold nothing up.
- A failed run stops everything but its fix, until a second attempt or the fix's own run passes.
  A missing, cancelled or unreadable run holds merging.
- A group takes every ready PR that fits, within the sizes of 0092.
- Windows tests and browser specs get the one rerun that Linux tests have. One that passes only
  then is listed as flaky in the job summary.

## Consequences
- When `main` breaks, another group may have merged before its run says so.
- Each merge's run names the commit that broke `main`.
- A larger group that fails costs one more run to find the PR at fault.
- A rare real failure can pass on the rerun. It is in the summary, not in the check's result.
- The marker that let two merges' runs overlap is gone, with the script that read it.

Retired wording: "Overlap the two actual push checks of a verified pair", "ci-pair"

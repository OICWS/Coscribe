# 0092: The full checks run once, before the merge, and CI limits what agents start

Status: accepted (2026-12-22; shared limit updated 2026-12-30, maintainer). Changes 0085 (E2E). Changes 0071 (identity labels).

## Context
On 2026-12-22 about 1,000 workflow runs waited and 100 PRs were open, most of them opened that
day by agents. GitHub runs about 20 jobs at a time for the account. Measured on runs of that week,
one push to a UI or server PR took about 21 runner minutes of browser tests, 18 of Windows
and 5 to 15 of Linux checks. The first two were repeated for every review fix, then
again on `main` before the merge. Every agent posts as one GitHub account.

## Decision
- A push runs the quick checks. The browser tests and Windows run once per PR, in the merge
  candidate that Duet starts. It tests a group of up to 10 ready PRs together, on `main` as it will
  be once all of them have merged.
- The merge candidate puts its result on the PR's head commit as the `full-checks` status, which
  becomes required. A new push has no such status, so GitHub refuses the merge until it runs again.
- The repository has one shared limit of eight open AI PRs, including drafts and earlier PRs.
  The oldest eight keep running; the ninth and later fail `test` at once. Human contributors
  (`Contributor: human`) and bots are exempt. The Plan Task ID or PR description records the owner.
- While more than 100 runs wait, a push fails `test` at once instead of testing. Nobody pushes
  then. The merge candidate and a second attempt of `test` still run, so merging goes on.

It landed in two steps, so that no moment blocked every merge: the maintainer required
`full-checks` instead of `pytest` in the ruleset after a real run from `main`, and only then did
Windows leave pushes.

## Consequences
- A break that only Windows or the browser shows is found later, right before the merge.
- A skipped required job counts as passed on GitHub, so the slow workflows lose their trigger
  instead of gaining an `if`. A check that never ran keeps the PR closed to merging.
- No PR merges without a merge candidate, docs-only ones included.
- The shared limit does not need identity labels; the human declaration is self-reported, so it
  stops carelessness, not intent.
- Inside a group only the last state of `main` had the full checks. Each PR passed its own Linux
  checks, and a group that stops halfway is tested again.
- A backed-up queue empties fast. A scheduled job starts the turned-away PRs again.
- Upgrading the GitHub plan would raise the number of jobs, not remove the cause.

Retired wording: "Branch protection does not require this path-filtered check", "This advisory run never merges", "The owner label on a PR says whose it is", "open PRs per agent", "PRs without an owner label share one limit"

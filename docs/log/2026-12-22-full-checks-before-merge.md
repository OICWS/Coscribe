# The full checks run in the merge candidate, and CI limits open PRs and a full queue (partly shipped)

Why: about 1,000 workflow runs waited on 2026-12-22. Collins approved four measures: cancel
replaced runs (#1887), test in two tiers, at most 5 open PRs per agent, and a brake (decision 0092).

## Shipped
- `Merge candidate` also runs Windows and, for the paths in `merge_candidate.E2E_PATHS`, the
  browser tests on each candidate (`candidate.yml`). It reports to the PR's head as `pytest`.
- `E2E` no longer starts on a push: about 21 runner minutes less for a UI or server PR.
- `scripts/ci_gate.py`, the first step of `test`: at most 5 open PRs per owner label, and no
  testing while more than 100 runs wait. A second attempt passes the brake, and `CI room` starts
  turned-away jobs again every half hour while there is room. `dots` and `planner` are registered owner labels.

## Not verified
- `CI room` on GitHub: it runs only from `main`.
- The merge candidate's new jobs and its report. The workflow runs only from `main`, so
  the first run after the merge shows whether GitHub accepts the reported `pytest`.

## Follow-ups
- After that run: take the pull request trigger off `windows.yml` and rename its `pytest` job, so
  only the merge candidate reports the required check. About 18 runner minutes less per push.
- `Windows more checks` (about 26 runner minutes, Slides editor changes) still runs on pushes.

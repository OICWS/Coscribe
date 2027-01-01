# Quick check notices (partly shipped)

Why: A PR can wait unnoticed after its quick checks finish.

## Shipped

- The separate [notice workflow](../../.github/workflows/quick-notice.yml) listens for
  [completed runs](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#workflow_run)
  of Coscribe CI, PR text and PR tests. Only default-branch code runs. Actions read
  covers run and job metadata, contents read covers checkout, and pull-requests
  write permits a public PR comment. GitHub grants broader PR rights than the one
  comment operation the script uses. No saved token or external destination.
- The [script](../../office-agent/scripts/quick_notice.py) checks the main ruleset
  and the latest associated runs for test, signature-lines, loosened, independent-review
  and fails-before. It announces the first pass per head and subsequent failures
  and recoveries. It ignores initial failures, including pending review. Only the
  shared account's same-repository open non-draft PRs targeting main qualify.
  The script checks hold, parked and needs-maintainer labels at selection and
  again just before posting. It reads no PR description for human declarations
  and interprets no discussion as permission. A human using the shared account
  or a verbal hold without a label can therefore still get a notice.
- Before posting, the script repeats the rules, runs, job results and bot marker
  reads and checks the live PR again. Changed evidence suppresses the notice.
  The coordinator must reconcile all holds, Planner and Duet decisions, and
  required gates independently. A quick-check change implies neither release
  readiness nor owner acceptance.
- The comment reports a snapshot of quick jobs only. It cannot establish acceptance,
  candidate validity or permission to merge. The sixth requirement, full-checks,
  comes from a separate dispatch. Neither that dispatch nor main pushes provide the
  same open-PR association. Keep the existing monitor for these and missed events.
  A late edit after the last read, a deleted marker, delayed API updates, 100 or more
  comments or runs, ambiguous metadata or changing rules can cause missed, stale
  or duplicate notices. Always recheck live evidence.
- Concurrent label events can cancel a higher-numbered duplicate. After verifying
  all associations, ignore completed cancellations before selecting the newest
  run. A newer queued, running, failed or inconclusive result blocks a pass.
- Marking a draft ready starts none of these workflows. If all three finished
  while it was a draft, the notice can be missed. A change to the required
  contexts or their app bindings silently suppresses notices until reconciled.
- For planning only, the similar CI room job took 12–33 seconds per run.
  The three source workflows had 167 PR runs on December 30 and 512 on
  December 29, 2026. These bound possible starts on those days. Neither
  duration nor volume has been measured for this notifier.

## Not verified

- external account — after approval and normal merge, observe the next ordinary
  eligible pass. Compare run and job IDs, head, single bot marker and connector
  receipt for that PR and comment ID. Verify no duplicate on the next unchanged
  completion. No manual dispatch. If delivery fails, retain the existing monitor
  and disable only Quick check notice through the coordinator.

# Verify the task a PR will close (shipped)

Why: A reference in prose can leave Development empty or close the larger goal too early.

## Shipped
- [Decision 0075](../decisions/0075-advisory-checks-for-shared-work.md) and [the verification
  command](../workflow.md#check-the-pr-against-github) cover the first advisory step of #1378.
  The read-only job uses the base policy. A missing policy requires manual verification.
- On `8aa2e3e6` the five open PRs agreed with GitHub on owners and closing links. The two
  dependency PRs needed no owner. #1356 lacked a partial-work explanation and #1338 used
  a nonstandard exception. All five recorded older bases, including the draft of #1392.
- The fixtures exercise a corrected parent closure, a third owner, stale reads and missing
  access. Removing the advisory job locally restored the original workflow byte for byte.

## Not verified
- A live fork and Actions token running the policy after it lands on the default branch.

## Follow-ups
- Track live errors, timing and reviewer effort per rule under #1378 before any promotion.

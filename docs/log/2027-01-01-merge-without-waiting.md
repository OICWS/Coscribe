# Merging no longer waits for main's own run (shipped)

Why: merging took a median of 3 hours after the last push, mostly PRs waiting their turn behind the
previous group's run on `main`. The measurements are in decision 0110.

## Shipped
- The merger starts the next group right after a merge, and puts every ready PR that fits in it.
- Every push to `main` keeps its own CI run. `main_gate.py`, run before each dispatch and merge, tracks the
  unfinished ones on GitHub: a failed one stops merging, a missing or unclear one holds it.
- Windows tests and browser specs rerun once. One that passes only then is listed in the summary, and
  a flaky browser spec keeps its trace.
- The pair marker and `pair_push_status.py` are removed.

## Not verified
- The time a round takes now. Compare it after about 20 merges.

## Follow-ups
- None.

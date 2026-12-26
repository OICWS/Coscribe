# Split long Linux test runs across three runners (partly shipped)

Pytest takes most of a full Linux run. Batch 48 R changes normal Coscribe CI only.

## Shipped
- Documentation checks and selections below 200 files still run in one job. For larger
  selections and full runs, `checks` builds the frontend once and collects the original
  pytest arguments. Three runners take disjoint files, longest first by Windows nightly
  timings, with test counts as the fallback. Each installs the Node tools.
- The required `test` checks all three sets of outcomes against that collection. It
  combines raw branch data for one SHA, tree, comparison base and run attempt. The
  full-suite floor stays at 88%. Pull requests retain the 80% changed-line check.
- Retry the entire run after a shard failure. See [the workflow](../workflow.md#pace).

## Not verified
- Hosted runner timing, queue delay, runner minutes and the Open XML SDK in the pilot.

## Follow-ups
- Compare equivalent real runs before accepting the pilot under #1341.

# A newer event cancels the pull request runs it replaces (shipped)

Why: on 2026-12-22 about 1,000 workflow runs were waiting. 261 were `PR text` and 247 were
`Strip generated lines`. 192 waiting `PR text` runs repeated another run of the same commit.

## Shipped
- `PR text` keeps one run per pull request. Opening one with four labels used to start five runs
  of five jobs each. A rerun has its own group, so it cannot cancel a
  newer run.
- `Standalone MCP wheel` cancels the older run on a new push.
- E2E cancels per shard. The `playwright` result job of a replaced run still fails, but no longer
  holds back the run of the newer push while it waits for a runner.
- `Strip generated lines` takes a runner only for a text that holds something to remove.

## Not verified
- The behaviour on GitHub, which shows only once this is on `main`.

## Follow-ups
- The required `pytest` job of `windows.yml` holds back newer runs the same way. The E2E
  change does not fit as it is: its shards wait for a `plan` job, so an older run's shards could
  start late and cancel the newer ones.

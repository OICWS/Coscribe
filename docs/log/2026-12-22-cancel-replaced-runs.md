# A newer event cancels the pull request runs it replaces (shipped)

Why: on 2026-12-22 about 1,000 workflow runs were waiting. 261 were `PR text` and 247 were
`Strip generated lines`. 192 waiting `PR text` runs repeated another run of the same commit.

## Shipped
- `PR text` keeps one run per pull request. Opening one with four labels used to start five runs
  of five jobs each. `Codex review rerun` checks for a newer run first, so it cannot cancel it.
- `Standalone MCP wheel` cancels the older run on a new push.
- The E2E `playwright` result job no longer keeps a cancelled run alive. It waited for a runner
  and held back the run of the newer push.
- `Strip generated lines` takes a runner only for a text that holds something to remove.

## Not verified
- The behaviour on GitHub, which shows only once this is on `main`.

## Follow-ups
- The required `pytest` job of `windows.yml` holds cancelled runs the same way. It still uses
  `always()`: a skipped required check counts as passed, so first confirm on a cancelled E2E run
  that `!cancelled()` reports `cancelled`, not `skipped`.

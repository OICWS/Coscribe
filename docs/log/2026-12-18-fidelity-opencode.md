# OpenCode baselines for edit fidelity (shipped)

The comparison in #1510 needs reproducible baseline runs on the same files, model and prompts.

## Shipped

- `evals.run` can send own or fidelity tasks to OpenCode alone, with OfficeCLI over MCP,
  or with three local Office skills. Each task has its own configuration and workspace.
- The same scoring and pricing code handles every arm. Summaries retain the arm on recheck.
  A scripted CLI exercises all three on two Word tasks without a real model.

## Not verified

- No live OpenCode, OfficeCLI, third-party skill or paid model run.

## Follow-ups

- #1510 B2 supplies reviewed tasks. Measurements by dots and publication in stage D remain open.

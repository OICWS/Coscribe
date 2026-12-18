# Stop Office evaluations on a provider warning (shipped)

Why: In the #1510 C preflight, a first-answer warning triggered two more
Coscribe attempts and all four arms continued to the next task.

## Shipped

- `evals.run` now records the warning on the task, skips retries and queued
  work and returns exit code 1 after the partial summary.
- The model callback catches provider errors before session recovery. OpenCode
  is killed on a warning from either pipe, including a partial line.
- Offline tests cover 429, quota and billing warnings for all four arms.

## Not verified

- No paid runs, live OpenCode or third-party skills.

## Follow-ups

- The pilot still needs separate access controls and shared rate limits.

# Stop Office evaluations on a provider warning (shipped)

Why: In the #1510 C preflight, a first-answer warning triggered two more
Coscribe attempts and all four arms continued to the next task.

## Shipped

- `evals.run` now records the warning on the task, skips retries and queued
  work and returns exit code 1 after the partial summary.
- Coscribe checks model, tool and session errors before a recovery request can
  reach the provider. OpenCode is killed on a warning from either pipe, including
  a partial line.
- Offline tests cover HTTP 402 and 429, “Insufficient Balance”, quota and billing
  warnings in all four arms. They also check that a 429 in a tool error blocks
  the next model request, even when the warning falls beyond the saved excerpt.

## Not verified

- No paid runs, live OpenCode or third-party skills.

## Follow-ups

- The pilot still needs separate access controls and shared rate limits.

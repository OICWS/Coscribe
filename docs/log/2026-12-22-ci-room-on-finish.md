# Start `CI room` when a CI run finishes (shipped)

Why: its schedule asks for a start every 30 minutes, but GitHub started it once in the first nine
hours after it merged. A pull request that a CI limit turned away could wait for hours.

## Shipped
- `CI room` runs each time `coscribe CI` finishes. The schedule stays as a backup.
- `docs/workflow.md` says so instead of promising half an hour.

## Not verified
- The new trigger on GitHub: a workflow started by another one runs only from `main`.

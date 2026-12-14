# Recover one approved PDF insertion across a delayed checkpoint (partly shipped)

The graph could ask again when the user had already approved the insertion.
The run now owns the answer for this one workflow shape (#1384, decision 0077).

## Shipped

- The answer and next attempt are recorded together. A retry consults the private action,
  pause and checkpoint before continuing. The run query exposes only the pause ID and verdict.
- A new question expires the previous answer. Changing the grant revokes the writer.
  Existing receipts still use the single-file recovery path. A paused task without a bound
  question asks the user to inspect the files and start a new run.
- The app sends the pause ID back when answering. The first question also accepts an
  older client's answer. A replacement question requires its own ID.

## Not verified

- Packaged installer, multiple application processes and power loss. Other workflow shapes
  retain their existing checkpoint behavior.

# The planner merges accepted frontend PRs (shipped)

Why: the maintainer now looks at a batch's frontend PRs before passing the batch's results to
the planner, so a separate "merge" reply for each frontend PR only slowed the batches down.

## Shipped
- Decision 0078 (changes 0070); `docs/workflow.md` ("Roles" and "Merge") and `docs/start-guide.md`: the maintainer's hand-over of a batch's results is
  the approval for its frontend PRs; the planner merges an accepted frontend PR (clean review,
  green CI including E2E, screenshots) in order, like any other.

## Not verified
- Nothing to run: a process change.

## Follow-ups
- None.

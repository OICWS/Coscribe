# Check write deliverables before starting subagents (shipped)

A read-only delegate can spend its model budget researching a task that requires editing a file.

## Shipped

- Agent and BackgroundAgent accept the name of the local write tool a deliverable requires.
  The runtime rejects mismatches before selecting the child model or creating a task.
- The delegation schema explains when to declare a writer. Actual writes still use the host's
  approval policy.

## Not verified

- Whether a live model consistently declares the write tool when asked to produce a file.

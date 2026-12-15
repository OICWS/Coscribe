# Read scheduled task JSON under the publication lock

Polling the task list and reading one task now share the store lock with replacement and deletion.
Both intermittent Windows PDF failures occurred while opening the run record for a poll.

## Not verified

The lock covers the server's threads. Separate processes do not share it.

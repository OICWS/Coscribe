# A fork keeps the saved model and effort (shipped)

A new conversation created by /fork used to reopen on the default model.
ThreadFiles.copy_for_fork now reads the source choice through ThreadModelStore
and saves a separate copy with the new ID. Without a saved choice the fork
keeps following the default. The usual availability check runs when it opens.

## Checked

The HTTP fork and subsequent WebSocket state cover both an explicit choice
with high effort and a conversation that still uses the default.

## Not verified

Live provider responses.

# Protect edits across conversations in a shared workspace (partly shipped)

Two conversations can read and edit the same file. An edit based on an older
revision can overwrite changes made while that conversation was working.

## Shipped

- The Doc editor checks the revision and returns the blocks and version from its own save or
  restore. On conflict, the draft stays with the conversation in the current app window while the
  user loads the latest version and reapplies edits.
- The text tools remember revisions read or saved by their conversation. Write, Edit, and MultiEdit
  refuse stale edits under the same file lock as the Doc editor. A fresh read lets the conversation
  review and retry. Existing calls without a prior read or save keep their previous behavior.

## Not verified

- The native Windows desktop app.

## Follow-ups

- Extend the revision contract to future MCP write tools (#1261) and review other write paths (#1264).

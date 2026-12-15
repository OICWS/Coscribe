# Review an unacknowledged Doc edit after restart (shipped)

Closing the panel during typing or losing a save reply could leave the only copy of an edit inside a disappearing editor.

## Shipped

- Doc changes go to a private per-conversation SQLite file under application state.
  A scoped file binding and editor ID isolate drafts. Sequence checks reject stale
  writes and stale clears. Deleting a conversation removes its database.
- Closing before autosave leaves a draft. Reopening offers changes beside the saved
  document. Apply uses the original version with the existing checked block save.
  Changed versions offer copy and discard. Opening alone never writes the draft back.
- Late save replies cannot take over a reopened editor. An uploaded picture follows
  its original paste position through typing in a different block.
- [Light](screenshots/2026-12-15-doc-draft-light.png) and
  [dark](screenshots/2026-12-15-doc-draft-dark.png) after a server restart.

## Not verified

A hard process loss before the draft request reaches storage and Windows Electron.

## Follow-ups

The remaining editors and attachment lifecycle stay in #1381.

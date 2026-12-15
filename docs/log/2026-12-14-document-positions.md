# Preserve a renamed document, a failed overwrite and a PDF selection

## Shipped

- Reusing a registered path after a rename assigns a distinct ID. Looking up, changing or
  removing a duplicate ID in an older registry logs the ambiguity and leaves both records alone.
- A file move with overwrite keeps the old destination beside it until the move succeeds.
  An exception restores it even if the copy already wrote part of the new file.
- Direct PDF edits compare page deletes and inserts at a given position with the revision
  that reader saw. A properties change, append or empty edit can still save, but a stale
  selection stays blocked until a fresh read. Scheduled approval still uses its own receipt.

## Not verified

- Physical cross-volume failures on Windows and process termination during a move.
  The broader document lifecycle and grouped writes remain under #1381.

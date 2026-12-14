# A generated Slides card checks the selection before changing the deck (shipped)

Why: A second reader could reorder a deck between a click and a delete. The card
then removed a different page and its comments. The same index could refer to a
different copy even when the file name and source both matched.

## Shipped

- #1403 reads the preview, order and available history actions together. The
  card sends that version for insert, duplicate, move, delete, undo, redo and
  discard. An old client without a version gets a conflict and must reopen.
- The server checks the package, page sources, manifest, comments and undo
  branch under the deck and comment locks before acting and before publication.
  Page saves check the selected source and recorded build. A conflict leaves
  the current deck, sources, comments and history intact.
- A browser test delays a real thumbnail delete until a second request has
  moved the slide. Route tests also compare files and cover repeated copies.

## Not verified

- Interactive Windows PowerPoint, writers outside the process during replacement
  and recovery after a process interruption.

## Follow-ups

- #1359 tracks unsent work across conflicts, grouped recovery and mixed decks.
  Imported native objects keep their own revision checks under decision 0072.

# Read-only Slides cards and stale edits (#1359)

## Shipped

Opening a generated deck finds a unique external rename by its package and slide hashes
without rewriting the manifest. A successful build or an explicit move updates the path.
An interrupted publication still goes through the existing recovery path.

The card returns the opaque page version unchanged on source saves and picture uploads.
It carries the deck content revision and a deck-local slide ID. The server checks both under the
deck lock. A stale selection, including a deleted last position, returns HTTP 409.
A comment refresh leaves the active editor mounted. Page edits carry forward current comments under lock. History and arrangement still require the full revision including comments.

The app stores IDs by source stem in the manifest and in undo history. This keeps identity
across SVG conversion, renumbering and undo. A copy receives its own ID. Older builds use
a deterministic stem-based ID until a write persists it. Imported decks retain their native
slide and shape IDs.

## Checked

Compared every file's bytes and modification time after opening a renamed deck, previewing
and switching slides, and after stale saves following a move or deletion. Checked ID
continuity on move and undo. Rechecked changing manifest bindings during preview.
Ran the card and active build browser tests with a local stub model.

## Not verified

Windows file sharing and interactive PowerPoint. External source renames outside the
app's arrangement operation have no identity mapping.

## Follow-ups

Later slices of #1359 cover object-level operations.

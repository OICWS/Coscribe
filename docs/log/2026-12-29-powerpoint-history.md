# Keep the PowerPoint version in slide history

Two presentations can have the same source pages and different PowerPoint
drawings. A history entry based only on page content cannot distinguish them.
After enough edits, retaining just the last generated version can also lose
the more recent PowerPoint starting point (#2083).

## Shipped

- Bind the current package and the page record to the same entry in the
  existing slide transaction. Check both inputs again before publication.
- Keep the last generation and the latest PowerPoint save through eviction.
  Undo stops at that external save. A later PowerPoint save starts a new run.
- Verify the archive, pages, picture inputs and revision before restoring.
  Leave the current version untouched if the stored files disagree.
- Keep recent panel comments across undo and redo. Check the discussion
  archived with each snapshot and the active discussion separately.
- After an approved rebuild, undo restores the previous file and pages.
  Redo restores the exact new build, even if the page count changed. Only
  that boundary needs an extra archive. Generated pages keep their editor.

## Follow-ups

- The next change in #2083 will call this transaction after proving an edit
  on a matching slide. This change does not enable a panel action.

## Not verified

- Windows desktop PowerPoint on a complete resaved file. Local tests replayed
  the slide and relationship XML from PowerPoint 16 in the Q3 package.

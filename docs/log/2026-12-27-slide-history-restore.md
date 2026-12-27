# Restore the last Coscribe version after long runs of slide edits (shipped)

Why: after 50 consecutive panel edits, discarding them restored an earlier
user edit and reported success. Redo only brought back one edit (#2083).

## Shipped

- The 50 snapshots include the latest Coscribe build. When older user edits
  fall out of the window, that build stays at the front.
- Discard refuses an old history that has already lost its Coscribe build.
  Redo restores the state visible just before discard, even after an ordinary
  undo. Further single edits can still be undone individually within the window.
- The redo destination belongs to the deck revision. The existing history
  digest, picture, package and publication checks apply to both operations.
- Discard records the last generated SVG archive's timestamps too. Redo
  restores the exact ZIP and embedded chart workbook dates after validation.

## Not verified

- Office: opening the restored file in desktop PowerPoint on Windows.

## Follow-ups

- The bilingual menu and dialog are a separate frontend change in #2083.

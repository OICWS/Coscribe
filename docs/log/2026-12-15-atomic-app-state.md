# Preserve private app records across interrupted writes (#1381)

## Shipped

Inspector notes, board undo history, conversation metadata (including groups and model preferences) and the design-system library (including per-chat choices and assets) use adjacent temporary files and the shared Windows replacement retry. Private JSON records share a writer outside the document reservation. The library JSON already retried replacement and now also cleans up a failed stage.

## Checked

All five fault cases failed on main. Interrupted the replace after staging, checked temporary cleanup, reopened the original notes, restored a page from its previous undo record and checked metadata, design settings, selected system and asset integrity. 70 focused tests passed including module cards and existing thread routes. Backend fast checks passed.

## Not verified

Real Windows file contention and power failure. Each file is replaced individually. A page edit and its undo record can still be interrupted between files.

## Follow-ups

None.

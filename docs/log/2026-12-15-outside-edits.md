# Keeping changes made outside Coscribe

## Shipped

A tracked deck rebuild checks the package before reading the page sources. If PowerPoint
changed only the width, review the external version before explicitly choosing to replace
it. A Doc block save compares its editor version at reservation. Reload the current Doc
or reread a changed workbook before applying edits again.

## Checked

The three regression cases compare file bytes after refusal and exercise a save from a
current base. The workbook writer already checked its recorded revision under lock.
One unchanged 30-slide save took 149.5 ms on f4691a04 and 152.6 ms with this change
on Linux tmpfs. Single observations cannot establish a typical slowdown.

## Not verified

Simultaneous writes by an external process at the instant of replacement.

## Follow-ups

None for this slice of #1381.

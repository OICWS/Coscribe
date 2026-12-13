# Native operations for imported presentations (#1366)

An imported deck can now advertise simple text changes, shape fill, safe deletion and
picture insertion. The original Office preview stays in place. Operations use native IDs
and a full package digest. A stale save, unsupported target or failed replacement leaves
the last revision intact. Undo and redo are bounded to the current process and thread.
See decision 0072. Files over 64 MiB, signed packages and protected decks keep the preview.

The tests cover 4:3 and widescreen decks, unchanged ZIP members, media relationships,
notes, undo, redo, denied replacement, connected shapes, rich text and stale HTTP writes.
The frontend controls and interactive Windows PowerPoint checks remain under #1359.

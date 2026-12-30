# A record Coscribe can't read is never written over (shipped)

Why: most of the app's small JSON records were read as empty when they could not be read, and the
next change then wrote the empty one over what was there (Batch 45 R5 in #1341, Bug 247 in #1609).
Sixteen modules also replaced files directly, which Windows refuses while a scanner holds the file.

## Shipped
- `coscribe/state_files.py` reads and replaces the app's own records. A change to a record that
  can't be read now is refused with a sentence the person can act on (503 from the server). A
  damaged one is first copied beside itself as `<name>.damaged-<hash>`.
- About forty modules use it: conversations, scheduled tasks, connectors, secrets, environments,
  permissions, the sandbox and its folder grants, the Slides undo history. Where the document is
  already saved, one entry is left out with a warning instead of failing the save.
- Renaming or deleting a group of conversations reads all its members first and changes the list
  last, so one that can't be read is never left in a group that is gone.
- A Doc's note of the person's edits keeps its record until the Doc has been read (Bug 247).
- A deck whose undo record is damaged can be built again; its older pages stay.
- The isolation self-test has one 60-second limit for its output and its end. A test that hangs is
  stopped and reported as failed; before, only the end had a limit.
- `tests/test_state_stores.py` runs every store against an unreadable and a damaged record, and
  fails when a module replaces a state file its own way.

## Not verified
- Stopping a hung self-test inside the Windows container: tests use an ordinary process.

## Follow-ups
- The page manifest of the standalone PowerPoint engine (`coscribe_pptx/manifest.py`) still reads
  as empty when it can't be read; the app builds in private copies, so no loss was found.

Group changes keep a private recovery record before moving the first conversation. If the
state folder stays unwritable through rollback, the next read or change, including after
restart, completes recovery before exposing the sidebar. The group-name list is published
last. Recovery changes only group membership, not the conversation's other fields.
After the new index is flushed, a delayed cleanup no longer reports the change as failed.

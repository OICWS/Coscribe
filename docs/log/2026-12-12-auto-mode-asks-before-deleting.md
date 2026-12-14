# Auto mode asks the person before it deletes or moves their file; Office lock files stay (shipped)

Why: a tester's workbook was open in Excel; after failed writes the model deleted Excel's
`~$transactions.xlsx` lock file from their folder in Auto mode with nobody asked (#1318).
Decision record: [0073](../decisions/0073-auto-mode-asks-the-person-before-it-takes-away-their-file.md).

## Shipped
- `DeleteFile`, `MoveFile`'s source and a write over an existing `~$` file (`Write`, or a
  `MoveFile` or `CopyFile` destination with overwrite) refuse it in every mode, and the refusal tells
  the model to ask the person to close the document (`tools/_workspace.py`).
- `MoveFile` checks a folder only after confirming access. It stops if it finds a `~$` file
  anywhere inside or cannot read a subfolder to check it.
- In the conversation's Auto mode a delete or move of an existing file this conversation didn't
  create goes to the person's card with the reason, not to the reviewer
  (`conversation/static_gate.py` verdict `person`, `conversation/approvals.py`). A file it
  created, by this session or its `.made.json` record, and the name it moved one to, still go to
  the reviewer. A move of a file the record holds carries its entry to the new name
  (`conversation/chat_files.py`, `runtime_lg/made_files.py`), so a later session still knows it.

## Not verified
- On Windows, with a real Excel holding a workbook open; the tests use plain files.

## Follow-ups
- A relative `~$name` path can't be read or written either: `Path.expanduser()` takes `~$name`
  for a user's home (another user's folder on Windows, an error elsewhere).
- Accept Edits still runs `DeleteFile` unasked, and a script or command can still delete.

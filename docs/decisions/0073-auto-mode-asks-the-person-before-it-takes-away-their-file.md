# 0073: Auto mode asks the person before it takes away their file, and no tool removes an Office lock file

Status: proposed (2026-12-12, issue #1318; Collins chose this fix in the project thread).
Narrows 0065: a delete, or a move of a file, that its static layer would leave to the reviewer
goes to the person when the file is one the conversation did not make.

## Context
A tester opened the workbook coscribe had made in Excel, then asked for one more change. The
write failed because Excel held the file; the model retried on timers and then deleted
`~$transactions.xlsx`, Excel's own lock file, from the tester's folder. Auto mode is the default
permission mode, and there a `DeleteFile` goes to the reviewer, which can't see the disk and
can't tell the person's file from a leftover. Nobody was asked.

## Decision
- **No tool removes an Office lock file.** `DeleteFile`, `MoveFile`'s source, and a write that
  would replace an existing one (`Write`, a `MoveFile` or `CopyFile` destination with overwrite)
  refuse a file whose name starts with `~$` (`WorkspaceScope.resolve`), whatever the mode, and
  `MoveFile` refuses a folder that holds one. The refusal asks the person to close the document
  so Office can remove its lock. Check folder contents only after confirming access. If the
  scan cannot read a subfolder, stop the move because renaming the parent can still succeed.
- **In the conversation's Auto mode, the person decides on taking away their file**
  (`StaticLayer.check`, verdict `person`): a `DeleteFile`, or a `MoveFile` whose source is an
  existing file this conversation didn't create with a file tool (in this session, or by its
  record `<thread>.made.json`), goes to the person's card, with the reason on it, not to the
  reviewer. A file the conversation created, and the name it moved one of those to, stays its
  own and goes to the reviewer as before.
- A scheduled run keeps its task's tier: it has nobody to ask. A conversation's own turn that
  runs with nobody present (a wake-up) refuses such a delete or move, as any card it can't show.

## Consequences
- Deleting or tidying the person's existing files in Auto mode asks once per file; "allow
  similar" on the card covers the rest as for any other call.
- Only the file tools are held to this: a script (`RunPython`) or a command can still delete,
  and goes to the reviewer as before. Accept Edits still runs a delete unasked (`WRITE_LOCAL`).
- An uploaded file counts as the person's, not the conversation's.

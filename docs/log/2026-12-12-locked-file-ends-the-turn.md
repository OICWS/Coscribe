# A file another program holds open ends the turn with a plain ask (shipped)

Why: a tester's workbook was open in Excel. The model was told to "ask the user to close it",
but retried on `WaitUntil` timers, talked of `EXCEL.EXE` and read-only attributes, and deleted
Excel's lock file (#1318).

## Shipped
- The tool error for a locked file (`runtime_lg/agent.py`, `_locked_file_message`) and a
  script's note (`tools/exec/script_guard.py`, `locked_file_note`) now say to end the turn and
  tell the user in plain words to close the file and say when to continue, with no retry,
  timer, process name, attribute change or touching the `~$` lock file.
- One sentence in the system prompt next to `Wait`/`WaitUntil` (`coordinator.py`): a file
  another program has open is not something to wait for. Snapshot updated.

## Not verified
- How the model follows it on a real Windows machine with Excel holding the file; no eval
  covers it yet.

## Follow-ups
- None beyond #1318's other parts.

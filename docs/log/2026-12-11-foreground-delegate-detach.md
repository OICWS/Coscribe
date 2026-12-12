# A follow-up releases the parent waiting on a delegated task (shipped)

A message sent during a foreground delegation could wait minutes for the child's report.

## What and why

`ChatSessionLG.add_steer` already calls `request_detach` with the conversation id, no
script filter and the reason `steer`. In `tools/exec/running.py`, that call signals each
matching script in `_RUNNING`. A foreground delegation now registers a future in the same
registry for the duration of the wait. The runtime owns the child and its record, so
`tools` needs no imports from higher layers. The session and frontend stay unchanged.

## Shipped

- Agent and DelegateToCode return the task id and explain the move to the background.
  Code already kept its runner alive on disconnect. Both use the existing background
  completion message to deliver the report.
- Stop cancels foreground children, including when a steer has just arrived and the
  parent has yet to resume. Script buttons still target only scripts.

## Not verified

- Windows desktop and live model or Codex accounts. The tests use a scripted model and
  a fake Codex server.

## Follow-ups

- Short Office task routing and retry coverage for ordinary sub-agents (#1196).

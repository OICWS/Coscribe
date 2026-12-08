# Agent takes run_in_background in place of BackgroundAgent (shipped)

Why: #1207 step 6. Claude Code runs a sub-agent in the background with an argument of Agent, not
a second tool; one tool costs one entry in the provider-cached tool list.

## Shipped
- `Agent(..., run_in_background=True)` returns `{task_id, status, description}` at once; without
  it Agent waits for the report as before (`runtime_lg/subagents.py`). With background agents off
  in Settings, the call is refused and says to call Agent without the argument.
- `BackgroundAgent` is gone; it and `spawn_agent_background` are in `RENAMED` and reach Agent.
  The coordinator's instructions, the config and the README say the new form.
- The task card binds an Agent call whose result is a record (a background run) to the item in
  progress; a waited-on Agent answers with text and binds nothing. The transcript says
  "Started a sub-agent" for one run in the background.

## Not verified
- With a real model; on Windows.
- A call by the old id has no `run_in_background`, so it waits for the report instead of
  returning at once. A saved conversation's BackgroundAgent call reads "Delegated to a sub-agent".

## Follow-ups
- TaskStop for sub-agents and background tasks (the rest of step 6).

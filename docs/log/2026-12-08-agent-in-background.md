# Agent takes run_in_background in place of BackgroundAgent (shipped)

Why: #1207 step 6. Claude Code runs a sub-agent in the background with an argument of Agent, not
a second tool; one tool costs one entry in the provider-cached tool list.

## Shipped
- `Agent(..., run_in_background=True)` returns `{task_id, status, description}` at once; without
  it Agent waits for the report as before (`runtime_lg/subagents.py`). With background agents off
  in Settings, the call is refused and says to call Agent without the argument.
- `BackgroundAgent` is gone; it and `spawn_agent_background` are in `RENAMED` and reach Agent,
  and `IMPLIED_ARGUMENTS` (`tool_titles.py`) adds `run_in_background=True` to a call by either:
  live (`run_found_tools_directly`), in the history the model is shown and in the UI's replay.
  A permission rule naming BackgroundAgent holds only for an Agent call run in the background
  (`former_names_of_call`).
  The coordinator's instructions, the config and the README say the new form.
- The task card binds an Agent call made with `run_in_background` to the item in progress; a
  waited-on Agent binds nothing, whatever its report says. The transcript says
  "Started a sub-agent" for one run in the background.

## Not verified
- With a real model; on Windows.
- A saved workflow step that names BackgroundAgent keeps its stored arguments (the step's
  tool name is renamed, its arguments are not).

## Follow-ups
- TaskStop for sub-agents and background tasks (the rest of step 6).

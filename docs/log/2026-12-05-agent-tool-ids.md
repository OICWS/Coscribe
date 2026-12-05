# The script, background, sub-agent and wait tools take their Claude Code style ids (shipped)

Why: #1207 step 2, after the file, Office, PDF, browser and web tools (#1224, #1228, #1232,
#1238, #1241, #1243, #1249); decision 0063.

## Shipped
- `run_python_script` is `RunPython`, `run_node_script` `RunNode`, `run_background_script`
  `RunScriptInBackground`, `run_background_command` `RunCommandInBackground`,
  `list_background_tasks` `ListBackgroundTasks`, `check_background_task` `CheckBackgroundTask`,
  `kill_background_task` `StopBackgroundTask`, `install_package` `InstallPackage`,
  `run_code_task` `DelegateToCode`, `spawn_agent` `Agent`, `spawn_agent_background`
  `BackgroundAgent`, `check_subagent_task` `CheckAgent`, `list_subagent_tasks` `ListAgents`,
  `stop_subagent` `StopAgent`, `review_work` `ReviewWork`, `sleep_for` `Wait`, `sleep_until`
  `WaitUntil`, `wake_on_event` `WaitForEvent`, `signal_event` `SignalEvent`, `list_wakes`
  `ListWakeUps` and `cancel_wake` `CancelWakeUp`. Every old id is in `RENAMED`.
- The kind rules read the original id (#1230), so none changed. Two checks that read a name from
  a saved history (the tool results context editing keeps, the files a review already looked at)
  compare through `current_tool_name`, so a history saved with the old ids still matches.
- Names that only look like a tool id kept theirs: the route functions `install_package` and
  the Python names the tools package exports.

- A sub-agent asked for a tool by its old id (`tool_names="run_python_script"`) gets it: the
  requested names go through `current_tool_name`.

## Not verified
- On Windows (no platform-specific code). A real model run with the new names.
- A person's own PreToolUse hook that tests for an old id (`tool_name == "run_python_script"`)
  no longer matches and stops vetoing without a sign, as decision 0063 accepts.

## Follow-ups
- Several e2e specs (approval, run in background, plan panel, slash menu) still stub the old ids;
  they pass through the rename, which keeps an end-to-end check of old ids.
- The rest (tasks, questions, conversations, skills, connectors, scheduled tasks, workflows), in
  `docs/plan.md`.

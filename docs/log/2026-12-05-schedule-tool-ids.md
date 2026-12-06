# The scheduled task and workflow tools take their Claude Code style ids (shipped)

Why: #1207 step 2, the last family after the file, Office, PDF, browser, web, script/agent, task
and skill tools (#1224 to #1256); decision 0063.

## Shipped
- `list_scheduled_tasks` is `ListScheduledTasks`, `create_scheduled_task` `CreateScheduledTask`,
  `edit_scheduled_task` `EditScheduledTask`, `pause_scheduled_task` `PauseScheduledTask`,
  `resume_scheduled_task` `ResumeScheduledTask`, `delete_scheduled_task` `DeleteScheduledTask`,
  `update_task_notes` `UpdateTaskNotes`, `draft_workflow` `DraftWorkflow`, `revise_workflow`
  `ReviseWorkflow` and `test_workflow` `TestWorkflow`. Every old id is in `RENAMED`, and every
  built-in tool now has its PascalCase id.
- A workflow draft in a conversation saved before the update is still found by its `draft_id`:
  the reader of the saved history compares through `current_tool_name`.
- A card left waiting across the update is decided under the tool's new id when the
  conversation resumes, so a task draft is shown for review again instead of being approved
  unasked (`approval_resume.py`).
- Names that only look like a tool id kept theirs: the `workflows` package's Python functions
  `draft_workflow` and `revise_workflow`.

## Not verified
- On Windows (no platform-specific code). A real model run with the new names.

## Follow-ups
- #1207's next steps (permission rules in Claude Code's form first), in `docs/plan.md`.

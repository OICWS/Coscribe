# The task, question, memory and conversation tools take their Claude Code style ids (shipped)

Why: #1207 step 2, after the file, Office, PDF, browser, web and script/agent tools (#1224 to
#1252); decision 0063.

## Shipped
- `task_create` is `TaskCreate`, `task_update` `TaskUpdate`, `task_list` `TaskList`,
  `ask_user_question` `AskUserQuestion`, `answer_question_card` `AnswerQuestion`,
  `exit_plan_mode` `ExitPlanMode`, `remember` `Remember`, `react_to_message` `React`,
  `list_conversations` `ListConversations`, `read_conversation` `ReadConversation` and
  `send_to_conversation` `SendToConversation`. Every old id is in `RENAMED`.
- The kind rules read the original id (#1230), so none changed. The transcript's wording for five
  of them (`TOOL_SUMMARIES`) is keyed by the new ids.
- Names that only look like a tool id kept theirs: a workflow's `remember` step kind, and the
  words `search_tools` matches on (`search_words.py` holds lowercase words, not ids).

- A question card left open in a conversation saved before the update is still seen as open and
  can be answered: the two readers of the saved history compare through `current_tool_name`.

## Not verified
- On Windows (no platform-specific code). A real model run with the new names.
- A person's own PreToolUse hook that tests for an old id (`tool_name == "task_create"`) no
  longer matches, as decision 0063 accepts for every renamed family.

## Follow-ups
- Skills, connectors and `search_tools`/`use_tool` (an invariant path), then scheduled tasks and
  workflows, in `docs/plan.md`.

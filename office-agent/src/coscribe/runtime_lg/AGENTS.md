# runtime_lg: the agent loop (LangChain/LangGraph), its middleware and the MCP connectors

## Purpose
Owns request/response middleware (`model_call.py`), at most one retry of a cut interactive invocation, never tools or the graph (`model_recovery.py`), and durable approved tool receipts with redacted replies (`effects.py`); agent graph construction from tool factories and risk metadata (`agent.py`, whose `on_context` feeds the context panel), the
deferred tool list (`tool_deferral.py`, the words its search matches on `search_words.py`, the edit tools a first Office read brings `first_read.py`), the chat model for a `provider:model` string and how hard
it thinks (`providers.py`, `effort.py`), approvals' helpers (`audit.py`, `auto_review.py` and the office rules it reviews by `review_rules.py`,
`exec_policy.py`), delegated sub-agents, foreground handoff and their ready-made roles (`subagents.py`, `subagent_kinds.py`), the host shared with Code (`delegate_runner.py`) and the graph adapter (`delegate_graph.py`, `delegate_progress.py`), ReviewWork's report in CheckDocument's shape (`review_report.py`), one streamed pass of a sub-agent or an agent step, which fails on a model gone quiet and tells the conversation's record of how the run went (`agent_stream.py`), the runner a workflow's agent step runs through
(`workflow_agent.py`, opt-in scheduled reads in `python_step.py`, its token cap `token_limit.py`, the sub-agents a high or full step starts `workflow_sub_agents.py`), the code module's entry point
(`code_agent.py`), MCP connectors, sign-in and result identity (`mcp.py`, `mcp_oauth.py`, `connector_results.py`),
scheduled graph execution (outcomes go through `workflows.drive_scheduled`) and self-wakes (`scheduled_tasks.py`, `selfwake.py`), binding one PDF approval to its run (`approved_pdf.py`, 0074) and asking a
connector for a task's new items (`connector_checks.py`, decision 0039), turning a
conversation into a skill (`skill_authoring.py`), the edit guard (Word review snapshots and this reader’s confirmed script outputs for Word, Excel and PowerPoint after `Read`, see `edit_guard.py` and `tests/test_office_revision_checks.py`), the files a conversation's own writes created, told to it as they happen (`made_files.py`), which model gets a picture it did not ask for (`picture_sight.py`), the order of the `TaskCreate` calls of one answer (`call_order.py`), the clearing of older tool results from each request (`context_editing.py`), the end-of-turn check of the plan and of the Word, Excel and PowerPoint files the turn wrote (`turn_checks.py`, `delivery_check.py`), and of a request of many parts against what those files and PDFs hold (`request_check.py`, `named_values.py`) and, after a request to take something private out, of what stayed in them out of sight (`removal_check.py`, `removal_office.py`, `removal_pdf.py`), the note on a repeated read (`turn_checks.py`), the repair of a tool call whose arguments a provider left inside DeepSeek's DSML markup (`dsml_calls.py`) and message-shape helpers (`messages.py`,
`tool_calls.py`), the arguments a call got nearly right and the refusal of those a tool does not take (`certain_arguments.py`, Bug 390). Does not own the turn itself, the approval cards or history
(`conversation/session.py`), the routes (`web/`), the tools (`tools/`) or the coordinator's
prompt (`coordinator.py`).

## Public interface
Agent and tools: `build_langgraph_agent`, `tool_name`, `SubAgentHost`, `SUBAGENT_MAX_STEPS`, `build_delegation_tools`, `build_review_work_tool`, `select_reviewer_tools`, `subagent_report`, `WorkflowAgentRunner`.
Approvals: `AuditDecision`, `AuditLog`, `AuditReason`, `AutoApproveReason`, `record_decision`, `redact_secrets`, `Verdict`, `STAGE_ONE_TOKENS`, `review_action`, `recent_user_requests`, `ExecPolicy`, `EXEC_POLICY_TOOL_NAMES`, `load_exec_policy`, `CODE_APPROVAL_RISKS`. Models: `resolve_chat_model`, `for_conversation`, `keeps_tool_list_fixed`, `without_thinking`.
Connectors: `connect_mcp_tools_lg`, `connect_one_mcp_server_lg`, `McpServerConnection` (loaded on first use: eager import costs 250 to 360 ms at startup). Sign-in: `McpOAuth`, `LoopbackCallback`, `NeedsSignIn`, `CallbackPortBusy`, `APP_REDIRECT_URI`, `SIGN_IN_TIMEOUT_SECONDS`. Deferral: `SEARCH_TOOLS_NAME`, `bound_tool_names`, `build_search_tools_tool`, `build_use_tool_tool`, `unwrap_use_tool_call`. Code tasks: `CODE_TASK_TOOL`, `CODE_COMMAND_TOOL`, `CodeTaskContext`, `build_code_task_tool`.
Storage: `chat_store.py` holds messages in indexed JSONL files. An unavailable message file raises `state_files.UnreadableChat` for its chat. Aggregate views skip its contents and cleanup withholds uncertain files. `open_chat_store` takes the state directory and refuses a linked store. Tests cover process death and concurrent writers in `tests/test_chat_store.py`. Chat search has no index: `ChatSaver.saved_with` scans the message files for candidate lines, and `CheckpointConversations.search` keeps only what the saved chat still shows, with words from before a compaction (`chat_search.py`, `tests/test_chat_search.py`). Runs: `execute_run`, `start_investigation`, `continue_workflow_run`, `fire_trigger_now`, `stop_run`, `poll_due_scheduled_tasks`, `reconcile_interrupted_runs`, `poll_due_wakes`, `SilentSocket`. `CheckpointConversations.open` opens it for both hosts. The checkpoint database stays bounded and off a full disk (`checkpoint_store.py`, Bug 51, `tests/test_checkpoint_pruning.py`): a chat marked with `CheckpointConversations.bound` drops a superseded checkpoint in the transaction that writes the new one, while scheduled and workflow runs keep all of theirs, since a retry can resume from an older one. `CheckpointConversations.prune` and `prune_stored` trim what was written before, keeping the latest, its parent and the last before each removal; `short_of_start` is the free space when too little is left for a turn. `checkpoints.py` supplies the host graph operations to workflows.
Skills and messages: `CheckpointConversations` (`conversation_source.py`: stored and live transcripts, scoped attachment references, tool outcomes and sidebar previews), `SkillSaveProposal`, `propose_skill_save_lg`, `write_skill_lg`, `extract_text`, `is_steer`, `render_transcript_lg`, `serialize_history_for_ws_lg`, `strip_mode_note`, `split_attached_files`, `tool_result_value`, `context_note`, `current_date_note`, `language_note`, `artifact_note`, `last_conversation_context`, `MODE_NOTES`, `answer_every_tool_call`, `chat_turn` (interactive plan, streaming, pauses, usage, title, Stop, side calls, history paging and mutations in `interactive.py`).
Callers import these from `coscribe.runtime_lg`, not a submodule.

## Depends on
`coscribe.chat_cleanup`, `coscribe.file_history`, `coscribe.code_runtime`, `coscribe.config`, `coscribe.runtime`, `coscribe.state_files`, `coscribe.thread_paths`, `coscribe.tool_titles`, `coscribe.tools`, `coscribe.workflow_spec`, `coscribe.workflows`.

## Invariants
- Changes to `tool_deferral.py` and `mcp_oauth.py` need independent review (`office-agent/CLAUDE.md`).
- The tool list bound to the model is the same for every conversation: the core tools plus
  `ToolSearch` and `UseTool`. Per-conversation data arrives in a tool result or a note on the
  user's message, never in a schema or the system prompt (`docs/decisions/0001-fixed-cached-tool-list.md`,
  `tests/test_tool_deferral.py`). `ToolSearch` reads a verified file type only from the current
  turn's message metadata. Only a bounded accounting-loss retry may add the real tools from the latest full search results in that turn; the next ordinary request retains the fixed list. Approvals, hooks and the audit log see the real tool name.
- A workflow's agent step gets a sub-agent's tool list minus the code module and the tools that need a person, plus its own `Agent`;
  every call, its sub-agents' too, comes to an interrupt, where its allowlist, read-only rule and the task's approval mode are held
  (decision 0028); a sub-agent's call that needs a person is refused, never waited on (decision 0051).
- Resolve Office text or links from retained MCP results before approval (`tests/web/test_connector_identity.py`).
- Hosted connectors use browser OAuth 2.1 with PKCE and no shared secret (`docs/decisions/0004-connectors-sign-in-once-in-the-browser.md`).
- Approvals are not a sandbox (`docs/decisions/0002-approvals-not-a-sandbox.md`): on Windows a
  script runs in an AppContainer where the self-test passed and a command in Codex's sandbox where
  it is set up (0021, 0022, `tools/exec`); off Windows, or let out of isolation, it runs as the user.
  An `ExecPolicy` rule can only allow, forbid or fall back to asking, never run anything.
- `runtime_lg` sits above `tools` and `runtime` and below `conversation`: it imports neither
  `conversation` nor `web`. A history never holds a tool call without a result, or the
  provider answers 400 (`answer_every_tool_call`).

## Tests
Synthetic graph responses: `tests/test_model_recovery.py`, `tests/test_openai_request_options.py`. `tests/test_tool_deferral.py`, `tests/test_first_read_tools.py`, `tests/test_certain_arguments.py`, `tests/test_unknown_fields.py`, `tests/test_tool_search_*.py`, `tests/test_mcp_lg.py`, `tests/test_mcp_tools.py`,
`tests/test_runtime_lg_*.py`, `tests/test_effort.py`, `tests/test_audit_log.py`,
`tests/test_exec_policy.py`, `tests/test_request_check.py`, `tests/test_named_values.py`, `tests/test_turn_checks.py`, `tests/test_subagent_tasks.py`, `tests/test_workflow_agent_runner.py`, `tests/test_code_agent.py`,
`tests/test_scheduled_runs_lg.py`, `tests/web/test_scheduled_pdf.py`, `tests/test_selfwake_resume.py`; the sign-in through the
server is in `tests/web/test_connectors.py`.

## Verify by hand
A hosted connector's sign-in with a real account (Notion, Linear, Google Workspace); a long
conversation on a real provider to see the prompt cache hold across tool calls.

## Reviewed
2026-10-14 (first card). 2026-12-12 (scheduled PDF approval and recovery). 2026-12-19 (file context for tool search and connector result identity). 2026-12-22 (request check at the end of a turn). 2026-12-24 (the chat store, one transaction for a new checkpoint and the one it replaces, and the context panel's hook). 2026-12-25 (the state directory opens the chat store; nothing converts an earlier database). 2026-12-29 (chat search; read against the code).

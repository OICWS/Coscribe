# conversation: one conversation's turns, approvals and history, shared by the server and the CLI

## Purpose
Owns `ChatSessionLG` (`session.py`: runs a thread's turns, holds the pending approvals and the
turn counters; being split into smaller modules, so check
the directory before assuming a piece is still in it), the turn text helpers (`turn_text.py`), chat display and tool hooks over the interactive runner (`turn_stream.py`), the approval card's before and after picture of a document edit (`edit_preview.py`), the hook commands run around tool calls (`tool_hooks.py`), the folder and skill changes between turns (`reconfigure.py`), the stream of one run to the tab (`turn_stream.py`) with transient Doc drafts (`doc_drafts.py`), the line each turn leaves about how it went, without the conversation's words (`turn_record.py`, decision 0045) and one failed turn written out as a file the person saves, to start an evaluation task (`turn_export.py`, decision 0052), what a stopped turn keeps for the next one (`stopped_turn.py`), the tools and agent a conversation is built with (`agent_assembly.py`, which also rebuilds them on a conversation's next use after a connector change), what each of its folders holds, from the file names, written by the side model (`folder_brief.py`), the notes and skills a folder keeps in `.coscribe/` and the person's trust in them (`workspace_folder.py`, decision 0044), the `permissions` of its accepted `settings.json` (`workspace_permissions.py`, decision 0048), the person's hooks, script policy and workspace rules as a workflow's steps meet them (`step_rules.py`, decision 0103), the workspace's rules on reading as the file tools and the approval step meet them (`read_rules.py`, decision 0106), a folder outside the workspace asked for from the chat and allowed for the workspace or this conversation only (`folder_access.py`, decisions 0048 and 0053), a package a script needs, installed from the chat once the person says yes (`package_install.py`, decision 0057), the offer to save a turn's job as a workflow or skill (`save_offer.py`), the approval decision (`approvals.py`: what
runs without asking, what is refused, what waits for a person) and its resolution and resume after a reconnect (`approval_resume.py`), what a card's "allow similar" covers and what the reviewer is told about a command (`approval_scope.py`), the calls Auto mode decides without its reviewer and what it shows the reviewer that it would misjudge (`static_gate.py`, decision 0065), the web read whose address carries what the conversation read from the person's files, sent to the reviewer (`provenance.py`, decision 0067) and the mode pill's state, Bypass mode included (`turn_text.py`, decision 0062), the two switches of Settings › Capabilities that hold coscribe's own tools from writing files and from making new artifacts (`capability_guard.py`), the parent write restriction during a delegate handoff, sub-agent, background task and inbox reports as
turns (`subagents.py`), the line that tells it the user changed slides in the app (`deck_edits.py`), a Doc (`docs_edits.py`) or a design's artboards (`board_edits.py`, which also writes the properties panel's edit into the page, and `board_undo.py`, which takes such edits back and does them again), joined in `user_edits.py`, the note that a question card is still open on the person's next message (`turn_text.py`, decision 0060), workflow drafting for the chat model and the save button
(`workflow_drafting.py`), the checkpointed history: replay, paging back, the background prune of superseded checkpoints after each turn (Bug 51), /compact, /clear, edit,
rewind and the export as one Markdown file (`history.py`, `export_text.py`, reading transcripts through `CheckpointConversations` and changing history through `chat_turn`), and its copy into a new conversation for /fork (`history.py`), a side chat's answer from that transcript, which adds nothing to the conversation (`side_chat.py`), the /create-skill dialogue (`skill_save.py`), what the side panel shows
(`activity.py`, `context_usage.py`), the registry of the decks, documents and spreadsheets coscribe made, which outlives the conversation that made each one, for the Artifacts page (`artifacts.py`, whose `ArtifactRegistry.mover` supplies the binding for recoverable same-folder Doc renames and whose `ArtifactRegistry.moved` rebinds an ID inside the file reservation, tested in `tests/test_move_registry.py`), where a file a conversation knew by an old path is after such a rename (`file_moves.py`: Outputs follows the file, and `renamed_away` tells the server to refuse the old path), the files a conversation created or was given that are its alone, offered for the Recycle Bin when it is deleted (`chat_files.py`), Dashboard previews rendered by `coscribe_dashboard` through `served_page` in `page_tools.py`, a Design canvas of artboards and the parts its pages share (`design_canvas.py`) and the script each artboard is served with that answers the panel's inspector (`board_inspector.js`), the read-only tools that let a conversation list them (`artifact_tools.py`), find and offer a connector from the server's catalog and what each conversation was offered (`connector_offer.py`, decision 0046), wait for connectors still connecting, whose tools then come in the next turn (`connector_wait.py`), tell the person on their desktop that a long task needs them, through the server's `notify` (`push_notification.py`), send the lines a running background task prints as they come (`monitor.py`), turn plan mode on from the model's side before a large task (`plan_mode_entry.py`), keep connector file links behind temporary references and save their bytes in the workspace (`connector_files.py`), look at a page as the app draws it, drawn in the computer's own Edge or Chrome (`page_tools.py`, `page_shot.py`), and look at a picture file or a render tool's preview (`look_image.py`), atomic writes of inspector notes, undo records, the sidebar's per-thread state and the model and effort a conversation last ran on, so a restart keeps them (`thread_meta.py`), the turn lock (`turn_lock.py`),  the open viewer's scoped identity (`open_file.py`), the chat
socket's message types (`wire.py`) and where events go, including note delivery (`events.py`). Does not own the
agent graph or its middleware (`runtime_lg`), the routes or the socket itself (`web`), or the
coordinator's tools and prompt (`coordinator.py`).

## Public interface
`ChatSessionLG`, `ThreadMetaStore`, `ThreadModelStore`, `question_answer`, `OfferLog`, `connected_note`, `OPENABLE_EXTENSIONS`, `open_in_os`, `renamed_away`, `ArtifactRegistry`, `failed_turns`, `find_turn`, `eval_candidate`, `WorkspaceFolders` (a folder's `.coscribe/` and accepted connectors, with `WorkspaceFolders.Panel` for reviewed notes in `workspace_memory.py`, references in `memory_turn.py` and per-item edits in `workspace_rules.py`), `WorkspacePermissions` (its accepted `settings.json` rules), `add_allowed_folder` (a folder into Settings' Allowed folders, decision 0053), `join_library` (a workspace's new folders into it),
`adopt_thread`, `describe_artifact`, a conversation's own files (`ChatFiles`), the daily removal of page previews nothing stored or on screen names (`PreviewCleanup`, `preview_cleanup.py`, `tests/test_preview_cleanup.py`); it also gives Settings › Storage the text of every stored conversation and whether one is at work, `viewer_file` (the scoped path, type and SHA-256 of the file open for one message), and a Design canvas's `is_canvas`, `canvas_folder`, `in_scheme`, `read_canvas`, `place_on_canvas`, `variables_style`, `CanvasError`, a page as the app serves it (`served_page`), an artboard exported as a PNG or an icon (`export_board`, `PageShotError`, `NoBrowser`, `NotSquare`) with the Edge or Chrome it draws with (`find_browser`), an artboard element edited from the properties panel (`plan_board_edit` for what it would write and `commit_board_edit` to write it with its undo step and the note for coscribe, `board_edit_file`, `BoardEditError`, `BoardElementChanged`), taken back and done again (`keep_for_undo`, `undo_board_edit`, `redo_board_edit`, `steps_left`, `NothingToUndo`, `PageWrittenSince`), what the Artifacts menu does to a file (`artifact_files.py`) `rename_file`, `copy_file`, `trash_file`, `ArtifactFileError`. `wire` is imported as a
module (`from coscribe.conversation import wire`) by tests and `scripts/gen_wire_ts.py`; that
import loads the package's `__init__`, so the whole session comes with it. Tests
still reach into `session` for private helpers and to patch it; do not copy that into `src`.

## Depends on
`coscribe.chat_cleanup`, `coscribe.private_history`, `coscribe.file_history`, `coscribe`, `coscribe.browser_viewport`, `coscribe.code_runtime`, `coscribe.config`, `coscribe.coordinator`, `coscribe.runtime`, `coscribe.state_files`,
`coscribe.runtime_lg`, `coscribe.thread_paths`, `coscribe.tool_titles`, `coscribe.tools`, `coscribe.workflow_spec`, `coscribe.workflows`.

## Invariants
- For a new document handoff, keep the draft's original revision and owner. See the
  [document lifecycle](../../../../docs/document-lifecycle.md) for private and shared state.
- `SearchAccount` in `thread_meta.py` holds the selected model's connection in memory only.
  Confirm it after opening the model or completing a switch. Invalidate the old turn before
  reloading providers. A saved alias alone cannot authorize a paid search.
- Only `coscribe.web` knows about HTTP: this package never imports FastAPI, Starlette or uvicorn
  (import contract, `lint-imports`); it talks to whoever is connected through `EventSink`.
- `wire.py` is stdlib only, and the chat socket's payloads match it: `tests/wire_check.py`
  validates every payload the test suite sends, and the checked-in TypeScript types equal what
  `scripts/gen_wire_ts.py` generates (`tests/test_wire_ts.py`). A new field of the state event
  also goes into the payload `tests/web/test_chat_modes.py` expects.
- The approval precedence lives in `approvals.py` only, but for the part a workflow's step can't skip,
  which `step_rules.py` asks for in the same order (decision 0103); the session keeps the pending futures
  and their resolution (`tests/test_approval_decisions.py`).
- A model's tools are built inside `WorkspaceScope.reading_under` (`AgentAssembly.tool_scope`), so rules on reading hold in them; an attached picture meets them in `sent_pictures.py`.
- Imports go downward: `conversation` sits under `web` and `cli` and above `coordinator` and
  `runtime_lg` (layers contract, `lint-imports`).

## Tests
`tests/web/test_chat_websearch.py`, `tests/test_approval_decisions.py`, `tests/web/test_workflow_rules.py`, `tests/web/test_read_rules.py`, `tests/web/test_sent_pictures.py`, `tests/test_static_gate.py`, `tests/test_provenance.py`, `tests/test_capability_guard.py`, `tests/web/test_chat.py` and its `test_chat_<topic>.py`
siblings (questions, stop, modes, history, hooks, policy, events, task drafts, messaging, trace),
`tests/web/test_prompt_injection.py`, `tests/web/test_threads.py` and its `test_thread_<topic>.py` siblings (approval preview, history,
uploads, folders, activity, files),
`tests/web/test_subagents.py`, `tests/test_subagent_tasks.py`, `tests/test_context_usage.py`,
`tests/test_turn_trace.py`, `tests/test_turn_export.py`, `tests/test_connector_offer.py`, `tests/test_connector_files.py`, `tests/web/test_chat_package_install.py`, `tests/test_wire.py`, `tests/test_wire_ts.py`, `tests/test_title_length.py`.

## Verify by hand
A real conversation on Windows with a real model: approval cards for a command and a file edit,
a sub-agent finishing while the tab is watching, /compact and /clear, the Outputs and Context
panels, a download from the browser tab saving without asking while a turn runs.

## Reviewed
2026-10-13 (first card; `session.py` was still being split, #162).

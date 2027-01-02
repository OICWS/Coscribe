# web: the local FastAPI server, its routes and the shared state behind them

## Purpose
Owns the server process: the app and `coscribe-web` entry point (`app.py`), the startup recovery
page (`startup_recovery.py`), background session hooks (`session_start.py`), shared state (`state.py`), one router
module per area under `routes/` (`ws.py` the chat and browser sockets; `threads.py`, `files.py`,
`skills.py`, `scheduled.py`, `task_reach.py` what a scheduled task can reach, its step write permission and a folder checked against it, `webhooks.py` a webhook task's address and key, `internal.py`, `slides.py` the Slides panel's reads, revision-checked page saves, order and history, and scoped native edits, `workspace_memory.py` the current folder’s reviewed notes and rules, `workspace.py` the Files panel's read-only listing, name search and raw files of a conversation's folders, `artifacts.py` the Artifacts page's list, thumbnails and opening (`artifact_adoption.py` registers what conversations created); `word_preview.py` converts a scoped copy of a DOCX into a temporary, versioned PDF for read-only preview; `settings/` and `connectors/` one module per
resource; `settings/config.py` holds the allowlists of `.env` settings the UI may read and write), request bodies (`schemas.py`), the connector catalog and the live connectors
(`connector_catalog.py`, `connector_manager.py`; `workspace_connectors.py` the ones a workspace keeps in `.coscribe/mcp.json`, decision 0048), the catalog as a conversation searches it and the wake of a conversation whose offered connector is connected (`connector_directory.py`, decision 0046), the provider catalog, the loop that fires due
wakes and scheduled tasks and starts the daily removal of unused previews (`scheduler.py`) and the listener a webhook task's events come to on
127.0.0.1 (`webhook_listener.py`, decision 0040), background events for the tray (`background_events.py`),
the browser panel (`browser_panel.py`, `browser_detect.py`) and the `Host`/`Origin` guard on every request and socket (`local_guard.py`). Does not own a conversation's turns
or approvals (`conversation/`), the agent (`runtime_lg/`) or the UI (`frontend/`, built into `static/`).

`chat_deletion.py` coordinates admission and restart cleanup after a conversation is deleted. `problem_report.py` makes the file about a problem with the app that the person reads and saves. `doc_drafts.py` keeps private Doc changes outside the workspace. `preview_revision.py` pins Office previews to their file digest. `spreadsheet_preview.py` and `spreadsheet_drawings.py` read a worksheet in the conversation's scope. `storage.py` lists every place Coscribe writes, with its size and what may be cleared, for Settings › Storage (`routes/settings/storage.py`): a new name in the state folder needs a place there, or `tests/test_storage_places.py` fails.

## Public interface
None re-exported: `__all__` is empty. Entry points: `create_app_lg` and `main` in `app.py`
(`coscribe-web`), which starts with no provider too (the first one added becomes the default). Route modules are reached through
`create_app_lg`; tests import them to patch (`tests/web/helpers.py` holds the shared fakes).

## Depends on
`coscribe.chat_cleanup`, `coscribe.private_history`, `coscribe.file_history`, `coscribe`, `coscribe.code_runtime`, `coscribe.config`, `coscribe.conversation`,
`coscribe.coordinator`, `coscribe.runtime`, `coscribe.state_files`, `coscribe.runtime_lg`, `coscribe.thread_paths`, `coscribe.tool_titles`, `coscribe.tools`,
`coscribe.workflow_spec`, `coscribe.workflows`.

## Invariants
- For document routes, handle [stale edits and lost replies](../../../../docs/document-lifecycle.md).
- `web` is the only package that imports FastAPI, Starlette or uvicorn (import contract). The one
  upward import, `web.app -> cli`, is listed in `pyproject.toml`; do not add another.
- `app.py` opens the network listener, an invariant path (`office-agent/CLAUDE.md`): it binds
  `127.0.0.1` by default and a change there needs an independent review. `app.py` is also a hot
  file: look at the open pull requests before editing it.
- A new WebSocket event is added to `conversation/wire.py` first; the tests check every payload
  against it. A route's request and response shapes are pinned by `tests/test_openapi_snapshot.py`.
- Every app uses `LocalOnlyGuard` (`local_guard.py`). Host and browser Origin must be loopback
  or in `COSCRIBE_ALLOWED_HOSTS`. Tests allow `testserver` in `tests/conftest.py` and use
  `TokenClient` from `tests/web/helpers.py`. WebSockets and writes require a launch token.
  GET routes must change nothing. List them in `tests/web/test_launch_token.py`.
- `GET /api/skills/connector-setup` selects one declaration by source, path, kind and name.
  Omit credentials, environment and headers. Keep arguments and URLs out of the package list.
- Hosted connectors sign in once in the user's own browser; the catalog lists no shared client
  secret (`docs/decisions/0004-connectors-sign-in-once-in-the-browser.md`).
- A new route test goes into the file of its domain under `tests/web/`, shared fakes into
  `tests/web/helpers.py`.
- Something new coscribe needs on the computer (a program, a runtime, a setup step) gets a check
  in `routes/settings/doctor.py` (`/doctor`), calling the feature's own lookup, and its module a
  line under that file in `docs/doc-map.toml`. Its `reason` is a fixed word or an exception's type: the problem report holds it and copies no text (decision 0102).

## Tests
`tests/web/test_*.py` by domain (chat, threads, connectors, settings, skills, scheduled,
subagents, internal), `tests/test_web_routes.py`, `tests/test_openapi_snapshot.py`,
`tests/web/test_local_guard.py`, `tests/web/test_launch_token.py`, `tests/test_browser_panel.py`, `tests/test_browser_detect.py`, `tests/web/test_problem_report.py`;
`frontend/tests/e2e/` runs the UI against a live server.

## Verify by hand
Check first run without a provider on a fresh Windows profile, desktop browser and connector login, and task completion in the tray.

## Reviewed
2026-12-14 (Slides selection and history routes, #1403).

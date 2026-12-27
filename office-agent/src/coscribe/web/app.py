"""FastAPI app: serves the chat WebSocket protocol and the static frontend.

Built on runtime_lg (the LangGraph-based runtime -- see runtime_lg/README.md
for the full migration history).

Reuses the existing frontend (web/static/*) unmodified -- the WS wire
protocol was kept identical to the old runtime's on purpose throughout the
migration, see runtime_lg/README.md's research notes. Plan Mode/Accept-
Edits/Compact/Hooks are wired in via conversation/session.py -- see that module's
docstring and runtime_lg/README.md for the design (interrupt_on membership
doubling as the plan-mode-blocked set; all-tools interrupt gating when
PreToolUse hooks are configured; checkpointer-state compaction). MCP tools
go through runtime_lg/mcp.py's connect_mcp_tools_lg (langchain-mcp-
adapters), not the removed tools/connect_mcp_tools -- see that module's
docstring for why.

One real behavioral gap vs. the old runtime, **now closed for MCP
connectors specifically, still open for everything else**: config changes
elsewhere (a new custom provider, a new/removed skill) still only take
effect for the next new thread/session, not every
already-open one: runtime_lg's create_agent() compiles a fixed graph once
(model and tools baked in), so an already-open ChatSession keeps whatever it was built with
until its process restarts or a fresh thread_id is opened, unless
something explicitly rebuilds that graph in place.

MCP connectors got that explicit rebuild after a real, live-reported bug:
a user enabled a connector mid-conversation and it had no effect on that
same, already-open thread (confirmed against this exact "next new session
only" gap). add_mcp_server/remove_mcp_server/bump_mcp_server_version below
now all call ConnectorManager.refresh_all_sessions_extra_tools() after mutating
the manager's tools, which hands them to every currently-open session; each
rebuilds its compiled graph in place (same checkpointer/thread_id) on its next
use, not all at once.
Providers/skills don't get the same treatment here: rebuilding
*every* open session's graph on *every* kind of config change is
meaningfully more work and risk than closing the one gap a real user
actually hit, so those remain "persists correctly, next session picks it
up," a decision made explicitly, not an oversight.
"""

from __future__ import annotations

import argparse
import asyncio
import functools
import html
import logging
import os
import sys
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from pathlib import Path
from typing import Any, overload
from weakref import WeakValueDictionary

from dotenv import dotenv_values, load_dotenv
from fastapi import Depends, FastAPI, HTTPException, WebSocket, WebSocketException
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool
from starlette.requests import HTTPConnection, Request

from .. import __version__
from ..code_runtime import (
    remove_stale_code_sidecars,
    shutdown_code_services,
)
from ..config import Settings
from ..conversation import ArtifactRegistry, ChatSessionLG, ThreadMetaStore
from ..runtime import (
    DEFAULT_ENVIRONMENT,
    LLMClient,
    ToolMetadata,
    empty_hooks_config,
    env_resolve_secret_for_display,
    load_custom_providers,
    load_hooks_config,
    prepare_env,
    resolve_env_keyring_refs,
    resolve_secret,
)
from ..runtime import (
    dotenv_path as _dotenv_path,
)
from ..runtime_lg import (
    CheckpointConversations,
    LoopbackCallback,
    McpOAuth,
    poll_due_scheduled_tasks,
    poll_due_wakes,
    reconcile_interrupted_runs,
)
from ..state_files import StateUnreadable, UnreadableChat
from ..thread_paths import InvalidThreadId, validate_thread_id
from ..tools import (
    SCHEDULED_THREAD_PREFIX,
    SkillInfo,
    enabled_skill_names,
    load_builtin_skills,
    load_skills,
    sweep_folder_grants,
)
from .background_events import BackgroundEventBus, agent_notifier
from .connector_directory import CatalogDirectory
from .connector_manager import ConnectorManager
from .environment_migration import migrate_to_environments
from .folder_grants import sweep_unused_folder_grants
from .local_guard import ALLOWED_HOSTS_ENV, LocalOnlyGuard, launch_token, page_with_token
from .provider_catalog import (
    BUILTIN_PROVIDERS,
    builtin_models,
    custom_models,
    model_row,
    provider_title,
)
from .routes import include_routers
from .routes.shared import _mask, _read_providers_raw
from .scheduler import Scheduler
from .session_start import SessionStartHooks
from .startup_recovery import StartupConfigError, serve_with_recovery
from .state import AppState
from .thread_files import ThreadFiles


def _oauth_page(message: str) -> str:
    """The page a connector's sign-in redirects the browser to."""
    return (
        "<!doctype html><meta charset=utf-8><title>Coscribe</title>"
        '<body style="font-family:system-ui,sans-serif;max-width:32rem;margin:20vh auto;'
        f'padding:0 1rem"><h2>Coscribe</h2><p>{html.escape(message)}</p></body>'
    )


# How long lifespan() blocks app startup on connect_mcp_tools_lg before
# letting a still-connecting server finish in the background instead --
# see lifespan's own comment. Same default Claude Code itself settled on
# (MCP_CONNECT_TIMEOUT_MS) for the identical problem.
MCP_STARTUP_TIMEOUT_SECONDS = 5.0


STATIC_DIR = Path(__file__).parent / "static"


class _NoCacheStaticFiles(StaticFiles):
    """Plain StaticFiles lets browsers cache app.js/style.css/index.html
    with only heuristic (best-effort, not guaranteed-fresh) revalidation --
    fine for a CDN-fronted public site, but this is a single local process
    whose static assets change on every `git pull` + restart, with nothing
    else forcing a refetch (no hashed filenames, no version query param).
    A stale-cached app.js after a redeploy is worse than it sounds: this
    script is one flat top-to-bottom file, so a single DOM id it references
    that a newer index.html has moved or removed throws partway through and
    silently kills every listener registered after that point -- which
    looks exactly like "nothing responds to clicks" with no visible error.
    """

    def file_response(self, *args: Any, **kwargs: Any) -> Response:
        response = super().file_response(*args, **kwargs)
        response.headers["Cache-Control"] = "no-store"
        return response


# A small, curated, hardcoded list -- not a live marketplace. Every entry is
# a hosted (remote) MCP server the user signs in to in their own browser:
# nothing is installed, no app is registered, and no company IT step is
# needed, so it works wherever the person can already open the service
# themselves. Each one was checked against the live server (2026-10-07): the
# registration call is accepted and the sign-in page is reached. A server that
# needs a pre-registered app -- Slack, Google Workspace, Box, HubSpot, and
# Dropbox, which lists a registration address but answers "only pre-registered
# trusted partners" -- or a company-approved app, like Microsoft 365 in a
# tenant that doesn't allow third-party apps, is left out on purpose.
# Anything else is still addable by hand from the Custom tab.
# git/github catalog entries (local git ops via mcp-server-git; GitHub
# issues/PRs/repo search via GitHub's own remote MCP server + an OAuth
# Device Flow sign-in) existed here and were removed -- coscribe's target
# user is a general office file/task automation assistant, not a developer
# tool. The Microsoft 365 entry (a community server run locally with npx,
# signing in by device code) was removed for the reasons above. Still
# addable by hand via the Connectors panel's Custom tab.

# Well-maintained official MCP servers that exist but are deliberately left
# out of MCP_CATALOG above -- these don't just need a path/token filled in
# via the Custom-tab prefill flow, they either overlap with an existing
# coscribe capability or raise a maintenance concern:
#   - Filesystem (npm `@modelcontextprotocol/server-filesystem`) -- overlaps
#     with coscribe's own workspace-scoped file tools
#   - Postgres (npm `@modelcontextprotocol/server-postgres`) -- its latest
#     release (0.6.2, not this repo's 2026.x calendar-versioned releases)
#     suggests it's seen less recent maintenance than the others above
# Both are still addable today via the Connectors panel's Custom tab (name +
# command + args + env) for anyone who wants them anyway.


def _load_settings_or_none() -> Settings | None:
    """None instead of an error exit on a config ValidationError, for a command that has nothing
    to do without settings."""
    path = prepare_env()
    try:
        return Settings(_env_file=path)  # type: ignore[call-arg]
    except ValidationError:
        return None


async def _start_mcp_connect(
    settings: Settings, mcp_oauth: Any, connectors: ConnectorManager
) -> asyncio.Task[Any] | None:
    """Connect the configured MCP servers, waiting only up to the startup timeout; a slow one
    finishes in the background. Returns the still-running task, if any, for shutdown to cancel."""
    mcp_connect_task: asyncio.Task[Any] | None = None
    if settings.mcp_config_path is not None:
        # Real, user-reported bug: this used to be a plain
        # `await connect_mcp_tools_lg(...)`, so the app didn't
        # start serving *anything* -- not even the splash/setup
        # page -- until every configured MCP server finished
        # connecting. A slow-to-start one (Playwright launching a
        # real browser process is the worst case) meant a real,
        # repeatable multi-minute wait on every single cold
        # start, unrelated to which desktop shell was used.
        # Mirrors Claude Code's own real fix for the identical
        # problem (MCP_CONNECT_TIMEOUT_MS, default 5s): wait up
        # to MCP_STARTUP_TIMEOUT_SECONDS, then stop blocking
        # startup on it -- asyncio.shield() keeps the connect
        # task itself running rather than cancelling it just
        # because this wait_for gave up on it.
        # Deferred import -- see the top-of-file comment above MCP_STARTUP_TIMEOUT_SECONDS.
        from ..runtime_lg import connect_mcp_tools_lg

        connect_task: asyncio.Task[Any] = asyncio.create_task(
            connect_mcp_tools_lg(
                settings.mcp_config_path,
                mcp_oauth.auth_for,
                connectors.reconnect_stale_connector,
                state_dir=settings.state_dir,
            )
        )
        mcp_connect_task = connect_task
        try:
            tools, connections = await asyncio.wait_for(
                asyncio.shield(connect_task), timeout=MCP_STARTUP_TIMEOUT_SECONDS
            )
            connectors.tools = tools
            connectors.connections.update(connections)
            mcp_connect_task = None
        except TimeoutError:
            # Still connecting -- let the app start serving
            # requests now (a session opened in this window
            # simply starts with fewer tools, same as any
            # mid-conversation connector add/remove already
            # behaves) and splice the result in once it's ready,
            # reusing the exact mechanism a live connector-add
            # already uses to reach already-open sessions.
            async def _finish_mcp_connect_in_background(
                task: asyncio.Task[Any],
            ) -> None:
                try:
                    tools, connections = await task
                    connectors.tools = connectors.tools + tools
                    connectors.connections.update(connections)
                    await connectors.refresh_all_sessions_extra_tools()
                except Exception:
                    logging.getLogger(__name__).exception(
                        "connect_mcp_tools_lg: background connect failed"
                    )
                finally:
                    connectors.starting = set()

            connectors.starting = connectors.configured_names()
            asyncio.create_task(_finish_mcp_connect_in_background(connect_task))
    return mcp_connect_task


def _make_lifespan(
    settings: Settings,
    checkpointer_holder: dict[str, Any],
    connectors: ConnectorManager,
    mcp_oauth: Any,
    scheduler: Scheduler,
    app_callback: Any,
) -> Callable[[FastAPI], AbstractAsyncContextManager[None]]:
    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        remove_stale_code_sidecars(settings.state_dir)
        async with CheckpointConversations.open(settings.state_dir) as checkpointer:
            mcp_connect_task: asyncio.Task[Any] | None = None
            sweep: asyncio.Task[Any] | None = None
            trim: asyncio.Task[int] | None = None
            try:
                checkpointer_holder["checkpointer"] = checkpointer
                await migrate_to_environments(settings, checkpointer)
                mcp_connect_task = await _start_mcp_connect(settings, mcp_oauth, connectors)
                interrupted = reconcile_interrupted_runs(settings.state_dir)
                if interrupted:
                    logging.getLogger(__name__).warning(
                        "Marked %d scheduled run(s) as failed -- still running at startup, "
                        "left over from a previous process that didn't shut down cleanly.",
                        interrupted,
                    )
                swept = await scheduler.sweep_orphaned_run_threads()
                if swept:
                    logging.getLogger(__name__).info(
                        "Deleted %d scheduled-run conversation(s) without a task or run record.",
                        swept,
                    )
                await scheduler.start()
                # This cleanup is independent of whether the app can start.
                sweep = asyncio.create_task(asyncio.to_thread(sweep_unused_folder_grants, settings))
                trim = asyncio.create_task(CheckpointConversations(checkpointer).prune_stored())
                yield
            finally:
                if trim is not None:
                    trim.cancel()
                await scheduler.stop()
                if mcp_connect_task is not None and not mcp_connect_task.done():
                    mcp_connect_task.cancel()
                    try:
                        await mcp_connect_task
                    except (asyncio.CancelledError, Exception):
                        pass
                # Each connection now owns a real, persistent subprocess (see
                # runtime_lg/mcp.py's module docstring) -- close them all here
                # rather than letting them leak past this process's own
                # shutdown (a lingering Playwright browser, most visibly).
                for connection in connectors.connections.values():
                    await connection.close()
                await connectors.workspaces.close()
                for task in list(connectors.sign_in_tasks):
                    task.cancel()
                await app_callback.stop()
                await shutdown_code_services()
                if sweep is not None:
                    await asyncio.gather(sweep, return_exceptions=True)

    return lifespan


def _configured_models(settings: Settings) -> list[str]:
    """Model membership only. The settings view separately resolves keys for display."""
    env = dotenv_values(".env")
    models = {
        provider["key"]: builtin_models(provider, env)[0]
        for provider in BUILTIN_PROVIDERS
        if env.get(provider["api_key_env"])
    }
    path = settings.providers_config_path
    if path is not None and path.is_file():
        for name, entry in _read_providers_raw(path)["providers"].items():
            models[name] = custom_models(entry)
    return [f"{name}:{model}" for name, ids in models.items() for model in ids]


def _providers_info(settings: Settings) -> dict[str, Any]:
    env_values = dotenv_values(".env")
    result: dict[str, Any] = {}
    for provider in BUILTIN_PROVIDERS:
        api_key = env_resolve_secret_for_display(env_values.get(provider["api_key_env"])) or ""
        if not api_key:
            continue
        models, default_model = builtin_models(provider, env_values)
        result[provider["key"]] = {
            "title": provider_title(provider["key"]),
            "base_url": None,
            "default_model": default_model,
            "models": [model_row(m, provider["key"]) for m in models],
            "masked_key": _mask(api_key),
            "builtin": True,
        }
    if settings.providers_config_path is not None and settings.providers_config_path.is_file():
        raw = _read_providers_raw(settings.providers_config_path)
        for name, entry in raw["providers"].items():
            api_key = resolve_secret(entry.get("api_key")) or ""
            base_url = entry.get("base_url", "")
            result[name] = {
                "title": provider_title(name),
                "base_url": base_url,
                "default_model": entry.get("default_model", ""),
                "models": [model_row(m, name, base_url) for m in custom_models(entry)],
                **{
                    field: entry[field]
                    for field in ("api_format", "api_version", "extra_headers")
                    if field in entry
                },
                "masked_key": _mask(api_key) if api_key else None,
                "builtin": False,
            }
    return result


async def _valid_thread_path(connection: HTTPConnection) -> None:
    if "thread_id" in connection.path_params:
        try:
            validate_thread_id(connection.path_params["thread_id"])
        except InvalidThreadId as exc:
            if connection.scope["type"] == "websocket":
                raise WebSocketException(code=1008, reason=str(exc)) from exc
            raise HTTPException(status_code=400, detail=str(exc)) from exc


def _startup_configuration(
    settings: Settings,
) -> tuple[dict[str, list[str]], dict[str, dict[str, str]]]:
    hooks_config: dict[str, list[str]] = empty_hooks_config()
    if settings.hooks_config_path is not None:
        try:
            hooks_config = load_hooks_config(settings.hooks_config_path)
        except (OSError, ValueError, TypeError, AttributeError) as exc:
            raise StartupConfigError("The hooks configuration could not be read.") from exc

    custom_providers: dict[str, dict[str, str]] = {}
    if settings.providers_config_path is not None:
        try:
            custom_providers = load_custom_providers(settings.providers_config_path)
        except (OSError, ValueError, TypeError, AttributeError) as exc:
            raise StartupConfigError("The model provider configuration could not be read.") from exc
    return hooks_config, custom_providers


@overload
async def _state_unreadable(connection: Request, error: Exception) -> JSONResponse: ...


@overload
async def _state_unreadable(connection: WebSocket, error: Exception) -> None: ...


async def _state_unreadable(connection: HTTPConnection, error: Exception) -> JSONResponse | None:
    if isinstance(connection, WebSocket):
        await connection.send_json({"type": "error", "message": str(error)})
        await connection.close(code=1008)
        return None
    return JSONResponse({"error": str(error)}, status_code=503)


def create_app_lg(settings: Settings | None = None) -> FastAPI:
    # Each provider SDK's own os.getenv() call needs unprefixed keys in the real process
    # environment, which Settings' own env_file parsing doesn't provide. Same dotenv_path() the
    # CLI's settings loading uses -- main() below always passes settings explicitly (via
    # _load_settings), so this branch only runs for a caller that constructs the app directly
    # with settings=None.
    dotenv_path = _dotenv_path()
    # override=True: see cli.py's _load_settings docstring -- a stale
    # ambient HTTP_PROXY/HTTPS_PROXY (or any other var) already set at
    # the OS level must not silently beat what the user actually wrote
    # into .env. Redundant, harmless work for anything _load_settings()
    # (cli.py) already resolved earlier in this same process (main()
    # below always calls that first); real work for a caller that
    # constructs the app directly with settings=None, skipping that path
    # entirely. See runtime/secrets.py's resolve_env_keyring_refs.
    load_dotenv(dotenv_path, override=True)
    resolve_env_keyring_refs()
    settings = settings or Settings(_env_file=dotenv_path)  # type: ignore[call-arg]

    hooks_config, custom_providers = _startup_configuration(settings)
    # Only used for its get_context_window() heuristic (see session.py) --
    # the old runtime's LLMClient.complete()/complete_stream() are never
    # called from this app, resolve_chat_model's LangChain models are. Kept
    # live-updated via register_custom_provider/deregister_custom_provider
    # in add_provider/remove_provider below (same calls web/app.py's client
    # already gets), even though the *chat* model for a new session is
    # resolved fresh from disk instead -- see _get_session below.
    context_window_client = LLMClient(custom_providers=custom_providers, live_context=False)

    settings.state_dir.mkdir(parents=True, exist_ok=True)

    sessions: dict[str, ChatSessionLG] = {}
    session_starts = SessionStartHooks(hooks_config["SessionStart"])
    meta_store = ThreadMetaStore(settings.state_dir)
    # Each app instance needs its own holder. Lifespan publishes the verified store before a
    # route can open a conversation. Slow MCP connections can add tools after that point.
    checkpointer_holder: dict[str, Any] = {}
    background_events = BackgroundEventBus()
    mcp_oauth = McpOAuth(settings.state_dir)
    connectors = ConnectorManager(settings, sessions, mcp_oauth.auth_for)
    connector_directory = CatalogDirectory(
        settings, connectors.connections, mcp_oauth, connectors.connecting
    )
    connectors.after_refresh = lambda: connector_directory.carry_on_offers(_get_session)

    def _oauth_callback_response(
        state: str, code: str | None, error: str | None
    ) -> tuple[int, str]:
        name = mcp_oauth.complete(state, code, error)
        if name is None:
            return 400, _oauth_page("This sign-in link has expired. Start again from coscribe.")
        if error:
            return 200, _oauth_page(f"Signing in to {name} didn't work: {error}.")
        return 200, _oauth_page(
            f"You're signed in to {name}. You can close this tab and go back to coscribe."
        )

    app_callback = LoopbackCallback(_oauth_callback_response)
    thread_files = ThreadFiles(settings)

    def _skills_by_name() -> dict[str, SkillInfo]:
        # Re-scanned on every call rather than kept: an upload adds to settings.skills_dir while
        # the server runs, and GET /api/skills and the select_skills check must see it. Skill
        # folders are few and cheap to stat.
        return {s.name: s for s in load_builtin_skills() + load_skills(settings.skills_dir)}

    # The initial scan creates the skills directory before /api/browse-dirs can list it.
    _skills_by_name()

    def _enabled_skills() -> set[str]:
        # One global on/off per skill (Settings > Skills), read fresh so a
        # toggle applies to the next session without a restart.
        return enabled_skill_names(settings.skills_dir, settings.state_dir)

    # A socket and a panel can open the same thread together. A deletion also waits
    # for its build so a late result cannot restore a session we just removed.
    session_locks: WeakValueDictionary[str, asyncio.Lock] = WeakValueDictionary()

    def _build_session(
        thread_id: str, folders: list[Path], tools: list[Any], loop: asyncio.AbstractEventLoop
    ) -> ChatSessionLG:
        providers = settings.providers_config_path
        return ChatSessionLG(
            thread_id=thread_id,
            settings=settings,
            context_window_client=context_window_client,
            custom_providers=load_custom_providers(providers) if providers is not None else {},
            extra_tools=tools,
            checkpointer=checkpointer_holder["checkpointer"],
            hooks_config=hooks_config,
            enabled_skill_names=_enabled_skills(),
            workspace_root=folders[0] if folders else settings.workspace_root,
            workspace_explicit=bool(folders),
            query_scope=thread_files.query_scope,
            extra_folders=folders[1:],
            configured_models=lambda: _configured_models(settings),
            connector_directory=connector_directory,
            notify=agent_notifier(background_events, thread_files.title_sidecar_path),
            loop=loop,
            defer_listeners=True,
        )

    async def _open_session(thread_id: str, folders: list[Path]) -> ChatSessionLG:
        tools = connectors.session_extra_tools(folders[0] if folders else settings.workspace_root)
        loop = asyncio.get_running_loop()
        return await run_in_threadpool(_build_session, thread_id, folders, tools, loop)

    async def _get_session(thread_id: str) -> ChatSessionLG:
        async with session_locks.setdefault(thread_id, asyncio.Lock()):
            if thread_id not in sessions:
                initial = thread_files.resolve_folders(thread_id)
                session = await _open_session(thread_id, initial)
                # The first choice moves only registered sessions. Recheck after each build
                # so only the session with the right tools takes callbacks on the server loop.
                while (
                    not initial
                    and not thread_id.startswith(SCHEDULED_THREAD_PREFIX)
                    and session.environment == DEFAULT_ENVIRONMENT
                    and (current := thread_files.resolve_folders(thread_id)) != session.folders
                ):
                    session = await _open_session(thread_id, current)
                sessions[thread_id] = session
                session.activate_listeners()
                session_starts.start(thread_id, scheduler.track_background)
            return sessions[thread_id]

    async def _get_session_async(thread_id: str) -> ChatSessionLG:
        session = await _get_session(thread_id)
        await session_starts.wait(thread_id)
        await connectors.prepare(session)
        return session

    async def _delete_thread_data(thread_id: str) -> bool:
        async with session_locks.setdefault(thread_id, asyncio.Lock()):
            return await _delete_locked(thread_id)

    async def _delete_locked(thread_id: str) -> bool:
        """Delete a thread's checkpoints plus every sidecar file that belongs
        to it -- otherwise a new thread later reusing the same id would
        inherit an old task list or workspace/skills choice. Returns
        whether any checkpoint existed."""
        checkpointer = checkpointer_holder["checkpointer"]
        await checkpointer.setup()  # see list_threads' identical comment
        lookup = "SELECT 1 FROM checkpoints WHERE thread_id = ? LIMIT 1"
        cursor = await checkpointer.conn.execute(lookup, (thread_id,))
        existed = await cursor.fetchone() is not None
        retain = (
            ArtifactRegistry(settings.state_dir).before_deletion(thread_id) if existed else None
        )
        await checkpointer.adelete_thread(thread_id)
        await asyncio.to_thread(ToolMetadata.delete_effects, settings.state_dir, thread_id)
        thread_files.delete(thread_id)
        ThreadMetaStore(settings.state_dir).delete(thread_id)
        sessions.pop(thread_id, None)
        if retain is not None:
            cursor = await checkpointer.conn.execute(lookup, (thread_id,))
            if await cursor.fetchone() is None:
                retain()
        return existed

    scheduler = Scheduler(
        settings,
        sessions,
        background_events,
        _get_session_async,
        _delete_thread_data,
        lambda: checkpointer_holder["checkpointer"],
        poll_due_wakes,
        functools.partial(poll_due_scheduled_tasks, connector_tools=connectors.session_extra_tools),
    )

    app = FastAPI(
        dependencies=[Depends(_valid_thread_path)],
        exception_handlers={StateUnreadable: _state_unreadable, UnreadableChat: _state_unreadable},
        lifespan=_make_lifespan(
            settings,
            checkpointer_holder,
            connectors,
            mcp_oauth,
            scheduler,
            app_callback,
        ),
    )
    app.add_middleware(LocalOnlyGuard, token=(token := launch_token()))
    # On app.state so tests publish to the bus _wake_poll_loop uses without
    # going through the SSE endpoint, which never completes.
    app.state.background_events = background_events

    @app.get("/")
    async def index() -> Response:
        return page_with_token(STATIC_DIR / "index.html", token)

    state = AppState(
        settings=settings,
        context_window_client=context_window_client,
        meta_store=meta_store,
        sessions=sessions,
        checkpointer_holder=checkpointer_holder,
        background_events=background_events,
        mcp_connections=connectors.connections,
        mcp_oauth=mcp_oauth,
        app_callback=app_callback,
        sign_in_tasks=connectors.sign_in_tasks,
        get_session=_get_session,
        get_session_async=_get_session_async,
        session_extra_tools=connectors.session_extra_tools,
        prepare_workspace_connectors=connectors.prepare,
        wait_for_session_start=session_starts.wait,
        skills_by_name=_skills_by_name,
        providers_info=lambda: _providers_info(settings),
        connector_tools=connectors.connector_tools,
        connect_and_register_mcp_server_lg=connectors.connect_and_register_mcp_server_lg,
        disconnect_mcp_server_lg=connectors.disconnect_mcp_server_lg,
        refresh_all_sessions_extra_tools=connectors.refresh_all_sessions_extra_tools,
        oauth_callback_response=_oauth_callback_response,
        thread_files=thread_files,
        delete_thread_data=_delete_thread_data,
        delete_run_threads=scheduler.delete_run_threads,
        execute_and_announce=scheduler.execute_and_announce,
        announce_run=scheduler.announce_run,
        track_background=scheduler.track_background,
        webhooks=scheduler.webhooks,
    )
    include_routers(app, state)

    app.mount("/static", _NoCacheStaticFiles(directory=STATIC_DIR), name="static")

    return app


def _watch_parent_windows(parent_pid: int) -> None:
    """Windows half of _exit_when_orphaned -- there's no re-parenting
    signal to poll, so this blocks on a handle to the parent process and
    exits the moment it's actually signaled. Best-effort: this is
    defense-in-depth on top of office-agent-desktop's own
    RunEvent::Exit/RunEvent::ExitRequested child.kill(), which is the
    primary cleanup path regardless of whether this succeeds.

    Two correctness details, not obvious from the WinAPI docs alone:
    OpenProcess returns a 64-bit HANDLE, but ctypes defaults a function's
    return type to a 32-bit int -- without explicit restype/argtypes the
    handle gets silently truncated to garbage. And only WAIT_OBJECT_0
    means the parent genuinely terminated; a bad/invalid handle yields
    WAIT_FAILED immediately, and treating that the same as "parent died"
    would kill a perfectly healthy sidecar moments after it starts."""
    import ctypes
    import threading
    from ctypes import wintypes

    synchronize = 0x0010_0000
    wait_object_0 = 0x0000_0000

    # typeshed's ctypes stub only defines WinDLL under sys.platform == "win32" --
    # this repo's mypy always runs on Linux/macOS dev machines, where the stub
    # doesn't expose it at all, even though this function itself only ever runs
    # on real Windows (guarded by the caller's own sys.platform check above).
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)  # type: ignore[attr-defined]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.WaitForSingleObject.restype = wintypes.DWORD
    kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]

    handle = kernel32.OpenProcess(synchronize, False, parent_pid)
    if not handle:
        return

    def watch() -> None:
        if kernel32.WaitForSingleObject(handle, 0xFFFF_FFFF) == wait_object_0:
            os._exit(0)

    threading.Thread(target=watch, daemon=True).start()


def _exit_when_orphaned() -> None:
    """When launched as office-agent-desktop's sidecar
    (COSCRIBE_EXIT_WITH_PARENT=1, set by the Electron shell -- or the
    now-legacy Tauri shell before it, which set the same flag -- when it
    spawns this process), exit if the parent dies -- even on an abrupt
    crash that skips the shell's own graceful kill of this process on
    quit. A no-op for the ordinary
    CLI/browser case (the env var is unset), and never runs at all
    unless a desktop shell opted in.

    COSCRIBE_PARENT_PID is the shell's own PID, passed explicitly
    rather than relying on os.getppid() alone. office-agent-desktop's
    packaging deliberately uses PyInstaller --onedir (see packaging/
    coscribe_server.spec's own docstring) specifically to avoid
    onefile's bootloader-in-the-middle problem, so getppid() would
    already point at the right process here -- but watching the
    explicit PID costs nothing and stays correct even if that changes.

    POSIX: poll the PID with kill(pid, 0) -- a liveness probe, no signal
    actually delivered. Windows has no equivalent, see
    _watch_parent_windows above."""
    if os.environ.get("COSCRIBE_EXIT_WITH_PARENT") != "1":
        return
    try:
        parent_pid = int(os.environ.get("COSCRIBE_PARENT_PID") or 0)
    except ValueError:
        parent_pid = 0
    parent_pid = parent_pid or os.getppid()

    if sys.platform == "win32":
        _watch_parent_windows(parent_pid)
        return

    import threading
    import time

    def watch() -> None:
        while True:
            time.sleep(1.5)
            try:
                os.kill(parent_pid, 0)
            except ProcessLookupError:
                os._exit(0)
            except PermissionError:
                pass  # alive, just owned by someone else -- keep watching

    threading.Thread(target=watch, daemon=True).start()


async def _run_web_server(host: str, port: int) -> None:
    def configured_app() -> FastAPI:
        settings = Settings(_env_file=prepare_env())  # type: ignore[call-arg]
        logging.basicConfig(level=settings.log_level)
        return create_app_lg(settings)

    await serve_with_recovery(configured_app, host, port)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Coscribe's local web UI.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    # Not used by anything at runtime -- exists so the packaged desktop
    # shell's installer can execute this binary once, immediately after
    # extraction, purely to make it exit instantly instead of actually
    # starting a server (which would bind a port and run forever). Real,
    # live-reported problem this addresses: Windows Defender's real-time
    # scan of a large, unsigned, freshly-extracted exe on its very first
    # execution can take long enough to look like the app hung -- the
    # splash page's own 180s failure UI would fire, sidecar log
    # completely empty the whole time, every single fresh install/update
    # ("每次新包第一次运行都是要启动很久"). Triggering that same one-time
    # scan-and-cache cost during the install step (where a moment's delay
    # is already expected and shown as installer progress) instead of at
    # the user's first real launch fixes the *experience*, not the
    # underlying OS/AV cost -- see
    # office-agent-desktop-electron/build/installer.nsh, which is what
    # actually calls this.
    parser.add_argument("--version", action="version", version=f"coscribe {__version__}")
    # Run by the uninstaller: the ACEs scripts' isolation wrote on the person's folders go too.
    parser.add_argument("--revoke-folder-grants", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.revoke_folder_grants:
        settings = _load_settings_or_none()
        if settings is not None:
            sweep_folder_grants(settings.state_dir, None)
        return

    _exit_when_orphaned()
    if args.host not in ("127.0.0.1", "localhost", "::1", "0.0.0.0", "::"):
        # Served under its own name on purpose: the Host check must accept it.
        os.environ[ALLOWED_HOSTS_ENV] = ",".join(
            filter(None, [os.environ.get(ALLOWED_HOSTS_ENV, ""), args.host])
        )
    asyncio.run(_run_web_server(args.host, args.port))


if __name__ == "__main__":
    main()

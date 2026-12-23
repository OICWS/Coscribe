"""Putting a conversation's agent together: which tools it is bound with, which of them
are approval-gated, how many are deferred behind ToolSearch, and what the context panel
measures. The session keeps the live state; this reads it and builds from it."""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Callable, Mapping, Sequence
from functools import cached_property
from pathlib import Path
from typing import Any, Protocol, cast

from langchain_core.tools import BaseTool

from ..code_runtime import code_service
from ..config import Settings, side_model_name
from ..coordinator import CORE_TOOL_NAMES
from ..runtime import (
    HEADER_PREFIX,
    Agent,
    LLMClient,
    SessionEnvironments,
    get_tool_metadata,
    redactor,
    request_headers,
)
from ..runtime_lg import (
    CODE_APPROVAL_RISKS,
    CODE_TASK_TOOL,
    CodeTaskContext,
    SubAgentHost,
    bound_tool_names,
    build_code_task_tool,
    build_delegation_tools,
    build_langgraph_agent,
    build_review_work_tool,
    build_search_tools_tool,
    build_use_tool_tool,
    chat_turn,
    keeps_tool_list_fixed,
    resolve_chat_model,
    select_reviewer_tools,
    tool_name,
)
from ..tool_titles import current_tool_name
from ..tools import (
    QUESTION_TOOL_NAMES,
    SCHEDULED_THREAD_PREFIX,
    TASK_DRAFT_TOOL_NAMES,
    ScheduledTriggerStore,
    TaskToolkit,
    WorkspaceScope,
    format_skill_listing,
    load_builtin_skills,
    load_skills,
    parse_run_thread_id,
)
from ..tools.web import build_http_tools
from .artifact_tools import artifact_mover, build_artifact_tools
from .capability_guard import held_plugin_tools, hold_to_capabilities, hold_to_plugins
from .chat_files import MadeFiles
from .connector_files import ConnectorFiles
from .connector_offer import ConnectorDirectory as ConnectorDirectory
from .connector_offer import build_connector_offer_tools
from .connector_wait import build_connector_wait_tools
from .context_usage import build_context_breakdown
from .events import EventSink
from .folder_brief import FolderBriefKeeper
from .monitor import build_monitor_tools
from .page_tools import build_page_tools
from .plan_mode_entry import build_plan_mode_entry_tools
from .provenance import CARRIERS
from .push_notification import Send, build_push_notification_tools
from .save_offer import SaveOffer
from .turn_text import build_instructions, usage_is_estimated
from .workspace_folder import WorkspaceFolders, under_own_variables

# Any fixed namespace keeps a conversation's id the same across restarts.
_SESSION_NAMESPACE = uuid.UUID("5d3c3f86-6f1e-4c62-9a43-2f3c1b3f5a0e")


def provider_session_id(thread_id: str) -> str:
    """The id a conversation's requests name it by where a custom provider's header asks for one:
    fixed for the conversation and random-looking, with nothing about the person in it."""
    return uuid.uuid5(_SESSION_NAMESPACE, thread_id).hex


def providers_for_session(
    custom_providers: Mapping[str, Mapping[str, str]] | None, thread_id: str
) -> dict[str, dict[str, str]]:
    """`custom_providers` with every extra header written out, the preset ones included, and
    "{session_id}" in them filled with the conversation's own id."""
    session_id = provider_session_id(thread_id)
    filled: dict[str, dict[str, str]] = {}
    for name, config in (custom_providers or {}).items():
        own = {key: value for key, value in config.items() if not key.startswith(HEADER_PREFIX)}
        headers = request_headers(config, session_id)
        filled[name] = own | {HEADER_PREFIX + header: value for header, value in headers.items()}
    return filled


# The model calls a scheduled run may make when its task can't be read for its own number.
UNATTENDED_MAX_TURNS = 150


class WriteObserver(Protocol):
    def wrote(self, path: Path) -> None: ...

    def moved(self, source: Path, destination: Path) -> None: ...


class AssemblyHost(Protocol):
    """What the assembly reads on the session it builds for."""

    thread_id: str
    settings: Settings
    workspace_root: Path
    extra_folders: list[Path]
    enabled_skill_names: set[str]
    hooks_config: dict[str, list[str]]
    model: Any
    _model_string: str
    _instructions: str
    _checkpointer: Any
    _custom_providers: dict[str, dict[str, str]]
    _context_window_client: LLMClient
    _context_window: int | None
    _last_usage_metadata: chat_turn.UsageMetadata | None
    _base_tools: list[Callable[..., Any] | BaseTool]
    _extra_tools: list[Callable[..., Any] | BaseTool]
    # Read by SaveOffer at the end of a turn.
    lg_agent: Any
    config: Any
    _stop_requested: bool
    _pending_approvals: dict[str, Any]
    _pending_questions: dict[str, Any]
    connector_directory: ConnectorDirectory | None
    notify: Send | None

    def is_workflow_run(self) -> bool: ...

    def tell(self, key: str, text: str) -> bool: ...

    @property
    def _turn_streamer(self) -> WriteObserver: ...

    def workspace_scope(self) -> WorkspaceScope: ...

    def tool_catalog(self) -> dict[str, Any]: ...

    @property
    def permission_mode(self) -> str: ...

    def _toggle_mode(self, mode: str) -> None: ...

    async def send_state(self, websocket: EventSink, *, with_turn: bool = False) -> None: ...

    _live_websocket: EventSink | None

    def _subagent_host(self, model: Any) -> SubAgentHost: ...

    def _build_draft_workflow_tool(self) -> BaseTool: ...

    def _build_revise_workflow_tool(self) -> BaseTool: ...

    def _build_test_workflow_tool(self) -> BaseTool: ...

    async def _take_steers(self) -> list[tuple[str, list[str], str]]: ...


def risks_of_gated_tools(lg_tools: list[Any]) -> dict[str, str]:
    """Every approval-gated tool's name -> its risk category, which the
    scheduled-run approval tiers key on (see _auto_approves)."""
    risks: dict[str, str] = {}
    for t in lg_tools:
        metadata = get_tool_metadata(cast(Any, t))
        if metadata.requires_approval:
            risks[tool_name(t)] = metadata.risk_category
        # The code module's commands and file changes are asked about under
        # these names; a name missing here would be approved without asking.
        if tool_name(t) == CODE_TASK_TOOL:
            risks.update(CODE_APPROVAL_RISKS)
    return risks


class AgentAssembly:
    def __init__(self, host: AssemblyHost) -> None:
        self._host = host
        self._side: tuple[str, Any] | None = None

    @cached_property
    def on_move(self) -> Callable[[Path, Path], None]:
        return artifact_mover(self._host.settings.state_dir)

    @cached_property
    def connector_files(self) -> ConnectorFiles:
        host = self._host
        return ConnectorFiles(host.settings.state_dir, host.thread_id, host.workspace_scope)

    @cached_property
    def folder_briefs(self) -> FolderBriefKeeper:
        return FolderBriefKeeper(
            Path(self._host.settings.state_dir),
            self.side_model,
            lambda: self._host.settings.folder_briefs,
        )

    @cached_property
    def workspace_folders(self) -> WorkspaceFolders:
        return WorkspaceFolders(Path(self._host.settings.state_dir))

    @cached_property
    def save_offer(self) -> SaveOffer:
        return SaveOffer(self._host, self.side_model)

    def folders(self) -> list[Path]:
        return [Path(self._host.workspace_root), *self._host.extra_folders]

    def script_env(self) -> dict[str, str]:
        """What scripts, commands and the code module get: the workspace's own variables over the
        `env` of the main folder's accepted `settings.json`. Read at each run, so a change to the
        file waits for the person again."""
        own = SessionEnvironments(self._host.settings.state_dir).get(self._host.thread_id)[
            "variables"
        ]
        return under_own_variables(
            self.workspace_folders.accepted_env(Path(self._host.workspace_root)), own
        )

    def shown_folders(self) -> list[dict[str, Any]]:
        """For the side panel: each folder's brief and what it keeps in `.coscribe/`."""
        return [
            {**brief, "workspace": self.workspace_folders.shown(Path(brief["path"]))}
            for brief in self.folder_briefs.shown(self.folders())
        ]

    def context(self, described: str) -> str:
        """`described` with what the folders hold and the notes and skills they keep."""
        folders = self.folders()
        return self.workspace_folders.context(
            self.folder_briefs.context(described, folders), folders
        )

    def side_model(self) -> Any:
        """The model for side jobs around a turn (`Settings.side_model`): the reviewer, the title,
        the suggestion. A picked model falls back to the conversation's, so a key without access
        to it still gets a title and a verdict."""
        main = self._host.model
        name = side_model_name(self._host._model_string, self._host.settings.side_model)
        if name == self._host._model_string:
            return main
        if self._side is None or self._side[0] != name:
            try:
                small = resolve_chat_model(
                    name,
                    providers_for_session(self._host._custom_providers, self._host.thread_id),
                )
            except (ValueError, ImportError):
                # A picked model that can't be built (a provider since removed) only costs more.
                return main
            self._side = (name, small)
        return self._side[1].with_fallbacks([main])

    def build_lg_tools(self, model: Any) -> list[Callable[..., Any] | BaseTool]:
        # self._host._base_tools ("domain" tools) combined with self._host._extra_tools
        # (MCP connector tools -- see __init__'s comment on why these are
        # kept separate) *before* appending Agent itself below -- a
        # sub-agent's own
        # selectable tool_names never includes Agent, and does include
        # MCP tools.
        combined_tools = [
            *self._host._base_tools,
            *(self.connector_files.wrap(tool) for tool in self._host._extra_tools),
        ]
        delegation_tools = build_delegation_tools(self._host._subagent_host(model), combined_tools)
        # The reviewer only ever gets read-only tools (document readers and
        # file listing/reading) -- independent verification of a generated
        # file's real content, never a way for it to change anything. See
        # select_reviewer_tools for why that also keeps it from pausing on
        # an approval.
        reviewer_tools = select_reviewer_tools(combined_tools)
        review_work_tool = build_review_work_tool(
            model, reviewer_tools, self._host.settings.state_dir
        )
        code_tools: list[Callable[..., Any]] = []
        if self._host.settings.code_module_enabled:
            code_tools.append(
                build_code_task_tool(
                    self._host._subagent_host(model),
                    CodeTaskContext(
                        service=lambda: code_service(self._host.settings),
                        model=lambda: self._host.settings.code_model or self._host._model_string,
                        folder=lambda: Path(self._host.workspace_root),
                        context_window=lambda: self._host._context_window_client.get_context_window(
                            self._host.settings.code_model or self._host._model_string
                        ),
                        env=self.script_env,
                    ),
                )
            )
        directory = self._host.connector_directory
        offer_tools = (
            [
                *build_connector_offer_tools(
                    directory,
                    self._host.settings.state_dir,
                    self._host.thread_id,
                    self._host.is_workflow_run,
                ),
                *build_connector_wait_tools(directory, self._host.tell, self._host.is_workflow_run),
            ]
            if directory is not None
            else []
        )
        return [
            *combined_tools,
            *delegation_tools,
            *code_tools,
            *offer_tools,
            self.connector_files.tool(),
            *build_monitor_tools(
                self._host.settings.state_dir, self._host.thread_id, self._host.tell
            ),
            *(
                build_push_notification_tools(self._host.notify, self._host.thread_id)
                if self._host.notify is not None
                else []
            ),
            *build_http_tools(self._host.settings.state_dir, self._host.thread_id),
            *build_artifact_tools(self._host.settings.state_dir, self._host.workspace_scope),
            *build_page_tools(
                self._host.workspace_scope, self._host.settings.state_dir, self._host.thread_id
            ),
            *build_plan_mode_entry_tools(
                lambda: self._host.permission_mode, self._enter_plan_mode, self._unattended
            ),
            review_work_tool,
            self._host._build_draft_workflow_tool(),
            self._host._build_revise_workflow_tool(),
            self._host._build_test_workflow_tool(),
        ]

    async def _enter_plan_mode(self) -> None:
        self._host._toggle_mode("plan")
        if self._host._live_websocket is not None:
            await self._host.send_state(self._host._live_websocket)

    def _unattended(self) -> bool:
        return self._host.is_workflow_run() or parse_run_thread_id(self._host.thread_id) is not None

    def build_lg_agent(
        self, model: Any, model_string: str, lg_tools: list[Callable[..., Any] | BaseTool]
    ) -> Any:
        # When PreToolUse hooks are configured, route *every* tool call
        # through the same interrupt point -- not just the ones that
        # already require human approval -- so a hook gets the chance to
        # veto a low-risk tool too, not just a gated one.
        # A read whose address can carry data out is held too, for Auto mode's provenance check.
        extra_interrupt_names = [
            tool_name(t)
            for t in lg_tools
            if self._host.hooks_config["PreToolUse"] or current_tool_name(tool_name(t)) in CARRIERS
        ]
        # `model_string` is taken as its own parameter rather than read from
        # self._host._model_string -- switch_model (below) calls this *before*
        # updating self._host._model_string (so a failed switch can revert
        # cleanly without ever having mutated it), so reading the field
        # here would silently compute auto_compact_tokens for the *old*
        # model on every switch. get_context_window is best-effort and
        # never raises (see LLMClient.get_context_window's own docstring),
        # so no try/except is needed around it here.
        auto_compact_tokens = max(
            1,
            int(
                self._host._context_window_client.get_context_window(model_string)
                * self._host.settings.auto_compact_threshold
            ),
        )
        core_names, defer = self.tool_binding(model_string, lg_tools)
        if defer:
            # A tool searched for is not in any schema, so a switched-off plugin's is not found.
            held = held_plugin_tools(self._host.enabled_skill_names)
            lg_tools = [
                t for t in lg_tools if tool_name(t) in core_names or tool_name(t) not in held
            ]
        made = MadeFiles(self._host.settings.state_dir, self._host.thread_id)

        def wrote(path: Path, created: bool) -> None:
            self._host._turn_streamer.wrote(path)
            made.wrote(path, created)

        def moved(source: Path, destination: Path) -> None:
            self._host._turn_streamer.moved(source, destination)
            made.moved(source, destination)

        plan = chat_turn.ChatPlan(
            build_instructions(self._host._instructions, defer_tools=defer),
            self._max_turns(),
            auto_compact_tokens,
        )
        return plan.bind(
            build_langgraph_agent,
            model,
            lg_tools,
            checkpointer=self._host._checkpointer,
            extra_interrupt_tool_names=extra_interrupt_names,
            question_tool_names=QUESTION_TOOL_NAMES | TASK_DRAFT_TOOL_NAMES,
            defer_tools=defer,
            core_tool_names=core_names,
            take_steers=self._host._take_steers,
            effect_state=self._host.settings.state_dir,
            redact=redactor(self._host.settings.state_dir),
            resolve_file=lambda path: self._host.workspace_scope().resolve(path),
            on_write=wrote,
            on_move=moved,
            open_tasks=lambda: TaskToolkit(
                self._host.thread_id, self._host.settings.state_dir
            ).open_tasks_note(),
        )

    def held_to_capabilities(self, agent: Agent) -> Agent:
        """The coordinator's agent with its file-writing tools following Settings › Capabilities."""
        host = self._host
        agent = hold_to_capabilities(agent, host.settings.state_dir, host.workspace_scope)
        return hold_to_plugins(agent, host.enabled_skill_names)

    def _max_turns(self) -> int | None:
        """A conversation has no cap unless one is set: its person stops a reply that runs on.
        A scheduled run has nobody watching, so it keeps the number its task is saved with."""
        host = self._host
        if not host.thread_id.startswith(SCHEDULED_THREAD_PREFIX):
            return host.settings.max_turns
        run = parse_run_thread_id(host.thread_id)
        task = ScheduledTriggerStore(host.settings.state_dir).load(run[0]) if run else None
        return task.max_steps if task is not None else UNATTENDED_MAX_TURNS

    def tool_binding(
        self, model_string: str, tools: Sequence[Callable[..., Any] | BaseTool]
    ) -> tuple[frozenset[str], bool]:
        """(the tools bound from the first request, whether any are left
        for ToolSearch). Connector tools stay deferred everywhere: four
        connectors were 394k tokens of schemas."""
        core = CORE_TOOL_NAMES
        if keeps_tool_list_fixed(model_string, self._host._custom_providers):
            connector_names = {tool_name(t) for t in self._host._extra_tools}
            core = core | {tool_name(t) for t in tools if tool_name(t) not in connector_names}
        defer = self._host.settings.defer_tools and any(tool_name(t) not in core for t in tools)
        return core, defer

    async def context_breakdown(self) -> dict[str, Any]:
        """Where this thread's context-window budget actually goes --
        backs the context-usage panel (ContextRing.tsx's expanded view).
        See context_usage.py's own module docstring for the measurement
        approach and its documented approximation.

        Recomputes the currently-enabled skills' own listing text fresh
        (rather than trying to re-extract it from the already-concatenated
        self._host._instructions) via the exact same load-then-filter-by-name
        expression __init__/set_enabled_skills/switch_model already use
        to build self._host._instructions in the first place -- guaranteed to
        match, since self._host.enabled_skill_names is the one shared input
        every one of those call sites feeds into build_coordinator_agent's
        own identical filter."""
        if self._host._context_window is None:
            self._host._context_window = await asyncio.to_thread(
                self._host._context_window_client.get_context_window, self._host._model_string
            )
        skills = [
            skill
            for skill in load_builtin_skills() + load_skills(self._host.settings.skills_dir)
            if skill.name in self._host.enabled_skill_names
        ]
        skills_listing = format_skill_listing(skills) if skills else ""
        usage = self._host._last_usage_metadata
        base_tools = list(self._host._base_tools)
        mcp_tools = list(self._host._extra_tools)
        core_names, defer = self.tool_binding(self._host._model_string, [*base_tools, *mcp_tools])
        if defer:
            # Only what a request sends counts; the rest waits behind
            # ToolSearch.
            bound = bound_tool_names(core_names)
            deferred = [t for t in [*base_tools, *mcp_tools] if tool_name(t) not in bound]
            base_tools = [t for t in base_tools if tool_name(t) in bound]
            base_tools.extend([build_search_tools_tool(deferred), build_use_tool_tool()])
            mcp_tools = [t for t in mcp_tools if tool_name(t) in bound]
        return await asyncio.to_thread(
            build_context_breakdown,
            instructions=build_instructions(self._host._instructions, defer_tools=defer),
            skills_listing=skills_listing,
            base_tools=base_tools,
            mcp_tools=mcp_tools,
            context_window=self._host._context_window or 0,
            auto_compact_threshold=self._host.settings.auto_compact_threshold,
            last_total_tokens=usage["total_tokens"] if usage else None,
            last_total_estimated=usage is not None and usage_is_estimated(usage),
        )


class _RebuildsOnUse(Protocol):
    def apply_pending_tools(self) -> None: ...


class RebuiltOnUse:
    """An attribute of a conversation that a connector change makes stale (its agent, its connector
    tools, the risks of its gated tools), read through `apply_pending_tools`: rebuilt on first use,
    not when the change is made, since rebuilding every open conversation at once ran on the
    server's loop, about a second each, and with dozens open held the whole server."""

    def __set_name__(self, owner: type, name: str) -> None:
        self._slot = f"_{name}_built"

    def __get__(self, host: _RebuildsOnUse | None, owner: type | None = None) -> Any:
        if host is None:
            return self
        host.apply_pending_tools()
        return vars(host)[self._slot]

    def __set__(self, host: _RebuildsOnUse, value: Any) -> None:
        vars(host)[self._slot] = value

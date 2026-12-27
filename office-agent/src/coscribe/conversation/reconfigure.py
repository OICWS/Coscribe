"""Changing what a live conversation works with -- its environment, its folders and its enabled
skills -- between turns. Both rebuild the tools and the agent against the new setting and put the
session back exactly as it was if the rebuild fails, so a bad folder or skill never leaves a
half-changed session."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from contextlib import AbstractContextManager
from pathlib import Path
from typing import Any, Protocol

from langchain_core.tools import BaseTool

from ..config import Settings
from ..runtime import Environments
from ..tools import (
    SCHEDULED_THREAD_PREFIX,
    PluginSwitches,
    SkillInventory,
    WorkspaceScope,
    disabled_skill_names,
)
from .agent_assembly import AgentAssembly
from .events import EventSink
from .folder_access import current_access, join_library
from .turn_lock import TurnLock


class ReconfigureHost(Protocol):
    """What the folder and skill changes read and rewrite on the session they belong to."""

    settings: Settings
    thread_id: str
    model: Any
    lg_agent: Any
    workspace_root: Path
    extra_folders: list[Path]
    enabled_skill_names: set[str]
    skills_by_slug: dict[str, Any]
    _browser_enabled: bool
    _workspace_explicit: bool
    _instructions: str
    _base_tools: list[Callable[..., Any] | BaseTool]
    _gated_tool_risks: dict[str, str]
    _context_window: int | None
    _turn_lock: TurnLock

    @property
    def _assembly(self) -> AgentAssembly: ...

    def _build_agent(self) -> Any: ...

    def history_scope(self) -> WorkspaceScope | None: ...

    def _build_lg_agent_with_risks(self) -> tuple[Any, dict[str, str]]: ...

    async def send_state(self, websocket: EventSink, *, with_turn: bool = False) -> None: ...


class SessionReconfigurer:
    def __init__(self, host: ReconfigureHost) -> None:
        self._host = host
        self._folders_changed = False

    def workspace_scope(self) -> WorkspaceScope:
        host = self._host
        readable, writable, _ = host.settings.reach_of(list(host.extra_folders))
        return WorkspaceScope(
            host.workspace_root,
            extra_readable=readable,
            extra_writable=writable,
            current_access=lambda folder: host.settings.selected_access(folder, host.extra_folders),
        )

    def track_extra_folders(self) -> AbstractContextManager[None]:
        """Keep the turn on its own list, including any independent chat grant."""
        host = self._host
        folders = host.extra_folders
        environments = Environments(host.settings.state_dir)

        def access(folder: Path) -> str | None:
            grants = environments.thread_folders(host.thread_id)
            return current_access(host.settings, grants, folders, folder)

        granted = [Path(p) for p in environments.thread_folders(host.thread_id)]
        return WorkspaceScope.track_extra_folders(
            folders,
            access,
            thread_folders=granted,
            preview_owner=(host.thread_id, host.history_scope),
        )

    async def _wait_idle(self, websocket: EventSink, refusal: str) -> bool:
        # A short wait, not an immediate refusal: resume_after_reconnect holds the lock
        # for a moment right after every connect. Waiting for a real turn instead would
        # stall this socket's receive loop, and with it the approval that turn may be
        # waiting on. Polled rather than wait_for(acquire()): on 3.11 a timeout racing
        # the acquire can leave the lock held with nobody to release it.
        loop = asyncio.get_running_loop()
        deadline = loop.time() + 2
        while self._host._turn_lock.locked():
            if loop.time() >= deadline:
                await websocket.send_json({"type": "error", "message": refusal})
                return False
            await asyncio.sleep(0.05)
        return True

    async def set_folders(self, paths: list[str], websocket: EventSink) -> bool:
        """Replace the folders -- any time between turns. The first is the main one
        (relative paths resolve there); none means the app's default workspace. Returns
        whether it took effect, so the caller persists only what is in use."""
        if not await self._wait_idle(
            websocket, "Wait for the reply to finish, then change folders."
        ):
            return False
        async with self._host._turn_lock:
            return await self._apply_folders(paths, websocket)

    async def set_environment(
        self, env_id: str, websocket: EventSink, revision: str | None = None
    ) -> bool:
        """Moves the conversation to another environment and into its folders. Only between
        turns: a running turn keeps the environment it started with."""
        host = self._host
        environments = Environments(host.settings.state_dir)
        refusal = "Wait for the reply to finish, then switch environments."
        if not await self._wait_idle(websocket, refusal):
            return False
        async with host._turn_lock:
            env = environments.get(env_id)
            if env is None:
                await websocket.send_json({"type": "error", "message": "That environment is gone."})
                return False
            if revision and (
                env_id != environments.environment_of(host.thread_id)
                or not environments.matches(env_id, revision)
            ):
                await host.send_state(websocket)
                await websocket.send_json(
                    {
                        "type": "error",
                        "message": "Workspace changed again. Review the latest update.",
                    }
                )
                return False
            return await self._apply_folders(
                env["folders"],
                websocket,
                commit=lambda: environments.assign(host.thread_id, env_id, expected=env),
            )

    async def workspace_saved(self, websocket: EventSink) -> None:
        """Only drop revoked grants. A save never moves a live chat."""
        before = list(self._host.extra_folders)
        self._drop_gone_folders()
        if self._host.extra_folders != before:
            self._folders_changed = True
        await self._host.send_state(websocket)

    async def add_folder(self, path: str, websocket: EventSink) -> bool:
        """One more folder, keeping the ones there are -- the default workspace stays the
        main one when none were chosen. Kept in the conversation's environment, except a
        scheduled run's, whose caller keeps it with the run."""
        host = self._host
        folder = Path(path).expanduser()
        current = [Path(host.workspace_root).resolve(), *host.extra_folders]
        if folder in current:
            return True
        paths = [str(p) for p in current] + [str(folder)]
        if not await self.set_folders(paths, websocket):
            return False
        if not host.thread_id.startswith(SCHEDULED_THREAD_PREFIX):
            Environments(host.settings.state_dir).add_folders(host.thread_id, paths, folder.name)
            await asyncio.to_thread(join_library, host.settings, [str(folder)])
            await host.send_state(websocket)
        return True

    async def _apply_folders(
        self, paths: list[str], websocket: EventSink, *, commit: Callable[[], None] | None = None
    ) -> bool:
        host = self._host
        chosen: list[Path] = []
        for raw in paths:
            folder = Path(raw).expanduser()
            if not folder.is_absolute() or not folder.is_dir():
                await websocket.send_json(
                    {"type": "error", "message": f"{raw!r} isn't an existing folder."}
                )
                return False
            if folder not in chosen:
                chosen.append(folder)
        previous = (host.workspace_root, host.extra_folders, host._workspace_explicit)
        host._context_window = None
        host.workspace_root = chosen[0] if chosen else Path(host.settings.workspace_root)
        host.extra_folders = chosen[1:]
        host._workspace_explicit = bool(chosen)
        failed = self._rebuild(commit)
        if failed is not None:
            host.workspace_root, host.extra_folders, host._workspace_explicit = previous
            await websocket.send_json(
                {"type": "error", "message": f"Could not use those folders: {failed}"}
            )
            return False
        # Written while the person types, so their first message can carry it.
        host._assembly.folder_briefs.refresh(host._assembly.folders())
        await host.send_state(websocket)
        return True

    def _rebuild(self, commit: Callable[[], None] | None = None) -> str | None:
        """Builds the tools and the agent again; on a failure leaves the session as it was and
        returns why."""
        host = self._host
        previous = host._instructions, host._base_tools
        try:
            agent = host._build_agent()
            host._instructions = agent.instructions or ""
            host._base_tools = list(agent.tools)
            lg_agent, risks = host._build_lg_agent_with_risks()
            if commit:
                commit()
        except Exception as exc:  # noqa: BLE001 -- a bad folder must not corrupt session state
            host._instructions, host._base_tools = previous
            return str(exc)
        host.lg_agent, host._gated_tool_risks = lg_agent, risks
        return None

    def refresh_folder_tools(self) -> str | None:
        """After a folder was allowed from the chat: the file tools' folder lists are fixed when
        they are built, so they are built again, mid-turn, before the refused call repeats."""
        failed = self._rebuild()
        if failed is not None:
            return f"The folder was allowed, but the tools could not be rebuilt: {failed}"
        self._host._context_window = None
        return None

    def folders_changed(self) -> None:
        """Remove revoked folders now; rebuilding the agent waits until the next safe use."""
        self._folders_changed = True
        self._drop_gone_folders()

    def apply_folder_change(self) -> None:
        if self._folders_changed:
            self._folders_changed = False
            try:
                self._drop_gone_folders()
                if self.refresh_folder_tools() is not None:
                    raise RuntimeError("Could not refresh folder permissions. Try again.")
            except Exception:
                # Never fall back to an agent built with the previous folder grants.
                self._folders_changed = True
                raise

    def _drop_gone_folders(self) -> None:
        """A folder taken off Allowed folders has left the workspace's stored folders; the open
        conversation lets go of it too, or `reach_of` would count it as the workspace's own and
        give it read and write."""
        host = self._host
        if host.thread_id.startswith(SCHEDULED_THREAD_PREFIX):
            return
        stored = Environments(host.settings.state_dir).for_thread(host.thread_id)["folders"]
        kept = {Path(f).expanduser().resolve() for f in stored[1:]}
        host.extra_folders[:] = [f for f in host.extra_folders if f.expanduser().resolve() in kept]

    async def refresh_plugins(self, websocket: EventSink) -> bool:
        """A global change also applies to an open chat before its next command."""
        host = self._host
        state = host.settings.state_dir
        skills = SkillInventory(host.settings.skills_dir, state)
        wanted = set(skills.selected) - disabled_skill_names(state)
        browser = PluginSwitches(state).enabled("browser")
        if (
            host.enabled_skill_names != wanted
            or host.skills_by_slug != skills.commands(wanted)
            or host._browser_enabled != browser
        ):
            previous = host.lg_agent
            await self.set_enabled_skills(wanted, websocket, announce=False)
            if host.lg_agent is previous:
                return False
            host._browser_enabled = browser
        return True

    async def set_enabled_skills(
        self, skill_names: set[str], websocket: EventSink, *, announce: bool = True
    ) -> None:
        """Replace the enabled skills, live, with no "once only" guard. Every call
        rebuilds the instructions and tools from scratch rather than adding skill text
        onto what a previous toggle left, so turning a skill off removes its listing."""
        host = self._host
        previous_instructions = host._instructions
        previous_base_tools = host._base_tools
        previous_lg_agent = host.lg_agent
        previous_gated_tool_risks = host._gated_tool_risks
        previous_enabled_skill_names = host.enabled_skill_names
        host.enabled_skill_names = set(skill_names)
        agent = host._build_agent()
        host._instructions = agent.instructions or ""
        host._base_tools = list(agent.tools)
        host._context_window = None
        try:
            new_lg_agent, new_gated_tool_risks = host._build_lg_agent_with_risks()
        except Exception as exc:  # noqa: BLE001 -- a bad rebuild must not corrupt session state
            host._instructions = previous_instructions
            host._base_tools = previous_base_tools
            host.lg_agent = previous_lg_agent
            host._gated_tool_risks = previous_gated_tool_risks
            host.enabled_skill_names = previous_enabled_skill_names
            host._context_window = None
            await websocket.send_json(
                {"type": "error", "message": f"Could not update skills: {exc}"}
            )
            return
        host.lg_agent = new_lg_agent
        host._gated_tool_risks = new_gated_tool_risks
        # A skill just saved via /create-skill must work in this same chat.
        host.skills_by_slug = SkillInventory(
            host.settings.skills_dir, host.settings.state_dir
        ).commands(host.enabled_skill_names)
        if announce:
            await host.send_state(websocket)

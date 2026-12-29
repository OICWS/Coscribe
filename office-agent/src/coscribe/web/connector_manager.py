"""The hosted and local MCP connectors a running app holds: their tools, their live
connections, and the rebuild of open conversations when either changes. Reads settings
and the state dir, nothing from FastAPI, so it runs without building the app."""

from __future__ import annotations

import asyncio
import logging
import weakref
from collections import defaultdict
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping
from contextlib import asynccontextmanager
from functools import partial
from itertools import count
from pathlib import Path
from typing import Any, Protocol

from ..config import Settings
from ..runtime import SecretError, get_tool_metadata
from ..tools import (
    ConnectorPermissions,
    apply_connector_permissions,
    connector_of,
    is_read_only,
    name_of,
    prepare_for_connect,
    validate_mcp_config,
)
from ..workflows import tool_description
from .routes.shared import _read_mcp_servers_raw
from .workspace_connectors import WorkspaceConnectors


class _OpenSession(Protocol):
    workspace_root: Path

    async def refresh_extra_tools(self, tools: list[Any]) -> None: ...


class ConnectorManager:
    def __init__(
        self,
        settings: Settings,
        sessions: Mapping[str, _OpenSession],
        auth_for: Callable[..., Any],
    ) -> None:
        self._settings = settings
        self._sessions = sessions
        self._auth_for = auth_for
        # Plain mutable attributes rather than module globals, since the app may be
        # built more than once (e.g. once per test). `tools` does NOT have the
        # guarantee of being filled before the first session opens, deliberately:
        # see the lifespan's MCP-connect comment in web/app.py for why a session opened very
        # early may briefly see fewer tools than a slow-to-connect MCP server will
        # eventually provide.
        self.tools: list[Any] = []
        # {server_name: McpServerConnection} for every currently-connected MCP
        # server -- each owns a persistent session/subprocess (see runtime_lg/
        # mcp.py's module docstring for why persistent, not the previous
        # per-tool-call default) that must be explicitly close()d when this
        # server disconnects/reconnects or the app shuts down, or its
        # subprocess (and, for Playwright, its browser) leaks past that point.
        self.connections: dict[str, Any] = {}
        self.sign_in_tasks: set[asyncio.Task[None]] = set()
        self._reconnecting: set[str] = set()
        self._connecting: set[str] = set()
        # The configured connectors a startup connect that outlasted its wait still owes, until
        # open conversations have their tools.
        self._starting: set[str] = set()
        self._startup_done = asyncio.Event()
        self._locks: defaultdict[str, asyncio.Lock] = defaultdict(asyncio.Lock)
        self._revisions = count(1)
        self._revision: dict[str, int] = {}
        self.reconnect_stale_connector = partial(self._reconnect_stale_connector, 0)
        # Run after every open conversation has the new tools, so a conversation woken by a
        # connection (a connector it offered) already has them.
        self.after_refresh: Callable[[], Awaitable[None]] | None = None
        # The folder and its connectors each open conversation was last given.
        self._given: weakref.WeakKeyDictionary[Any, tuple[Path, str]] = weakref.WeakKeyDictionary()
        self.workspaces = WorkspaceConnectors(
            settings.state_dir, self._connect_workspace, self.refresh_all_sessions_extra_tools,
            self._track,
        )  # fmt: skip

    def _track(self, task: asyncio.Task[None]) -> None:
        self.sign_in_tasks.add(task)
        task.add_done_callback(self.sign_in_tasks.discard)

    async def _connect_workspace(self, name: str, config: Any) -> tuple[list[Any], Any, str | None]:
        from ..runtime_lg import connect_one_mcp_server_lg

        return await connect_one_mcp_server_lg(name, config)

    async def prepare(self, session: _OpenSession) -> None:
        """Before each of a conversation's turns, the chat's or one run unattended: its main
        folder's connectors as the person accepts them now, also after it moved to another
        folder."""
        root = Path(session.workspace_root)
        await self.workspaces.watch(root)
        given = (root, self.workspaces.key(root))
        if self._given.get(session) != given:
            self._given[session] = given
            await session.refresh_extra_tools(self.session_extra_tools(root))

    def session_extra_tools(self, folder: Path | None = None) -> list[Any]:
        """The connector tools conversations get, under the permissions set in Settings >
        Connectors; with `folder`, also the connectors that folder keeps, which replace one of
        the same name. Those ask before every call (their tools are EXTERNAL, whatever the
        server says of them): a permission set for a connector of that name was for another
        server."""
        own = self.workspaces.tools(folder) if folder is not None else []
        names = {connector_of(tool) for tool in own}
        shared = [tool for tool in self.tools if connector_of(tool) not in names]
        permitted = apply_connector_permissions(
            shared, ConnectorPermissions(self._settings.state_dir).load()
        )
        return permitted + own

    def connecting(self) -> list[str]:
        """The connectors still connecting: at startup, after a hung call, or added just now."""
        return sorted(self.starting | self._reconnecting | self._connecting)

    def configured_names(self) -> set[str]:
        path = self._settings.mcp_config_path
        try:
            return set(_read_mcp_servers_raw(path)["mcpServers"]) if path is not None else set()
        except (OSError, ValueError):
            return set()

    def connector_tools(self, name: str) -> list[dict[str, Any]]:
        permissions = ConnectorPermissions(self._settings.state_dir).load().get(name, {})
        prefix = f"{name}_"
        result = []
        for tool in self.tools:
            if connector_of(tool) != name:
                continue
            full_name = name_of(tool)
            bare = full_name[len(prefix) :] if full_name.startswith(prefix) else full_name
            title = (getattr(tool, "metadata", None) or {}).get("title") or (
                bare.replace("-", " ").replace("_", " ").strip().capitalize()
            )
            result.append(
                {
                    "name": full_name,
                    "title": title,
                    "description": tool_description(tool).split(". ")[0],
                    "read_only": is_read_only(tool),
                    "policy": permissions.get(full_name, "ask"),
                }
            )
        return result

    def tool_detail(self, server: str, tool_name: str) -> dict[str, Any] | None:
        """Keep full descriptions and schemas out of the four-second status poll.
        Inspect only the named connection's registered tools, including blocked ones."""
        if server not in self.connections:
            return None
        for tool in self.tools:
            if connector_of(tool) != server or name_of(tool) != tool_name:
                continue
            schema = getattr(tool, "args_schema", None)
            if isinstance(schema, type) and hasattr(schema, "model_json_schema"):
                schema = schema.model_json_schema()
            return {
                "name": tool_name.removeprefix(f"{server}_"),
                "description": getattr(tool, "description", None) or tool_description(tool),
                "input_schema": schema if isinstance(schema, dict) else None,
            }
        return None

    @staticmethod
    def from_state(state: Any) -> ConnectorManager:
        # AppState exposes the manager through its bound methods.
        manager = state.connect_and_register_mcp_server_lg.__self__
        assert isinstance(manager, ConnectorManager)
        return manager

    @property
    def starting(self) -> set[str]:
        return self._starting

    @starting.setter
    def starting(self, names: set[str]) -> None:
        self._starting = names
        if names:
            self._startup_done.clear()
        else:
            self._startup_done.set()

    @asynccontextmanager
    async def change(self, name: str) -> AsyncIterator[None]:
        # Startup publishes its entire batch at once, even after its timeout.
        # A change must see that connection before it can close or replace it.
        async with self._locks[name]:
            if name in self.starting:
                await self._startup_done.wait()
            if name in self._reconnecting:
                self._invalidate_stale_callbacks(name)
            yield

    async def disconnect_mcp_server_lg(self, name: str) -> None:
        async with self.change(name):
            await self.disconnect_locked(name)

    async def disconnect_locked(self, name: str) -> None:
        self.tools = [t for t in self.tools if get_tool_metadata(t).category != f"mcp:{name}"]
        connection = self.connections.pop(name, None)
        if connection is not None:
            self._invalidate_stale_callbacks(name)
            await connection.close()

    def _invalidate_stale_callbacks(self, name: str) -> None:
        # A tool call on a closed session can report failure after its replacement
        # is already healthy. Each connection keeps the callback it was given.
        revision = self._revision[name] = next(self._revisions)
        self.reconnect_stale_connector = partial(self._reconnect_stale_connector, revision)

    def _reconnect_stale_connector(self, revision: int, name: str) -> None:
        """A connector call hung or hit a dead session: connect it afresh in
        the background, once at a time per connector."""
        lock = self._locks[name]
        if name in self._reconnecting or lock.locked() or name in self.starting:
            return
        if revision < self._revision.get(name, 0):
            return
        self._reconnecting.add(name)

        async def reconnect() -> None:
            try:
                # A manual change can finish between scheduling and running this task.
                if lock.locked():
                    return
                async with lock:
                    if revision < self._revision.get(name, 0):
                        return
                    mcp_config_path = self._settings.mcp_config_path
                    if mcp_config_path is None or not mcp_config_path.is_file():
                        return
                    entry = _read_mcp_servers_raw(mcp_config_path)["mcpServers"].get(name)
                    if entry is None:
                        return
                    config = validate_mcp_config({"type": "mcp", "name": name, **entry})
                    await self.replace_locked(name, config)
                    await self.refresh_all_sessions_extra_tools()
            except Exception:  # noqa: BLE001 -- the Connectors page shows it as not connected
                logging.getLogger(__name__).warning(
                    "Reconnecting connector %r failed", name, exc_info=True
                )
            finally:
                self._reconnecting.discard(name)

        self._track(asyncio.create_task(reconnect()))

    async def connect_and_register_mcp_server_lg(
        self, name: str, config: Any, connect_timeout: float | None = None
    ) -> tuple[bool, str | None]:
        async with self.change(name):
            # OAuth starts its connect in a separate task, possibly behind Remove.
            if self._settings.mcp_config_path is not None and name not in self.configured_names():
                return False, "not found"
            return await self.replace_locked(name, config, connect_timeout)

    async def replace_locked(
        self, name: str, config: Any, connect_timeout: float | None = None
    ) -> tuple[bool, str | None]:
        """Close the previous session before opening its replacement under change(name)."""
        await self.disconnect_locked(name)
        # Deferred import: runtime_lg.mcp drags in langchain_mcp_adapters and the mcp
        # SDK, ~250-360 ms of startup for a user with no MCP servers.
        from ..runtime_lg import connect_one_mcp_server_lg

        try:
            config = prepare_for_connect(config, self._settings.state_dir)
        except (SecretError, RuntimeError) as exc:
            return False, str(exc)
        extra = {} if connect_timeout is None else {"connect_timeout": connect_timeout}
        self._connecting.add(name)
        try:
            new_tools, connection, error = await connect_one_mcp_server_lg(
                name, config, self._auth_for, on_stale=self.reconnect_stale_connector, **extra
            )
        finally:
            self._connecting.discard(name)
        if connection is None:
            return False, error
        if not new_tools:
            # Connected, but a connector with no tools is no use, and its
            # session would otherwise stay open with nothing to close it.
            await connection.close()
            return False, "The server connected but offers no tools."
        self.tools.extend(new_tools)
        self.connections[name] = connection
        return True, None

    async def refresh_all_sessions_extra_tools(self) -> None:
        """Hand every open conversation the connectors' tools as they are now; each rebuilds its
        agent on its next use (`RebuiltOnUse` in `conversation/agent_assembly.py`). Called once at
        the end of each connector-changing route, not from inside connect or disconnect, which add
        and bump call back to back."""
        tools = self.session_extra_tools()
        for session in self._sessions.values():
            root = Path(session.workspace_root)
            self._given[session] = (root, self.workspaces.key(root))
            own = self.workspaces.tools(root)
            await session.refresh_extra_tools(self.session_extra_tools(root) if own else tools)
        if self.after_refresh is not None:
            await self.after_refresh()

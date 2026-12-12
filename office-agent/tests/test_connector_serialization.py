"""Exercise Settings and stale callbacks on the same event loop."""

import asyncio
import json
from types import SimpleNamespace
from unittest.mock import Mock

import httpx
import pytest
from fastapi import FastAPI

from coscribe import runtime_lg
from coscribe.runtime import tool_metadata
from coscribe.web.connector_manager import ConnectorManager
from coscribe.web.routes.connectors import maintenance, servers

from .web.helpers import _settings


@pytest.fixture
async def connectors(tmp_path, monkeypatch):
    path = tmp_path / "mcp.json"
    entries = {name: {"command": "uvx", "args": [name]} for name in ("a", "b")}
    path.write_text(json.dumps({"mcpServers": entries}), encoding="utf-8")
    settings = _settings(tmp_path, mcp_config_path=path)
    manager = ConnectorManager(settings, {}, Mock())
    started = {name: asyncio.Event() for name in entries}
    release = asyncio.Event()
    live = []
    calls = []

    class Connection:
        async def connect(self, name):
            calls.append(name)
            started[name].set()
            await release.wait()
            live.append(self)

        async def close(self):
            live.remove(self)

    async def connect_one(name, config, auth, **kwargs):
        connection = Connection()
        await connection.connect(name)

        def tool():
            """Fake connector tool."""

        tool.__name__ = f"{name}_tool"
        tool_metadata(tool, risk_category="READ", category=f"mcp:{name}")
        return [tool], connection, None

    monkeypatch.setattr(runtime_lg, "connect_one_mcp_server_lg", connect_one)
    state = SimpleNamespace(
        settings=settings,
        connector_tools=manager.connector_tools,
        mcp_connections=manager.connections,
        connect_and_register_mcp_server_lg=manager.connect_and_register_mcp_server_lg,
        disconnect_mcp_server_lg=manager.disconnect_mcp_server_lg,
        refresh_all_sessions_extra_tools=manager.refresh_all_sessions_extra_tools,
        mcp_oauth=Mock(),
        app_callback=Mock(),
        sign_in_tasks=manager.sign_in_tasks,
    )
    app = FastAPI()
    app.include_router(servers.router(state))
    app.include_router(maintenance.router(state))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test/api/mcp/servers/"
    ) as client:
        yield SimpleNamespace(
            manager=manager, client=client, started=started, release=release, live=live, calls=calls
        )
        release.set()
        await asyncio.gather(*manager.sign_in_tasks)


async def test_retry_during_automatic_reconnect(connectors):
    c = connectors
    c.manager.reconnect_stale_connector("a")
    await asyncio.wait_for(c.started["a"].wait(), 2)
    retry = asyncio.create_task(c.client.post("a/reconnect"))
    await asyncio.sleep(0)
    c.release.set()
    assert (await retry).json()["connected"]
    await asyncio.gather(*c.manager.sign_in_tasks)
    assert c.live == [c.manager.connections["a"]]
    assert len(c.manager.tools) == 1


async def test_remove_during_reconnect_and_queued_retry(connectors):
    c = connectors
    first = asyncio.create_task(c.client.post("a/reconnect"))
    await asyncio.wait_for(c.started["a"].wait(), 2)
    remove = asyncio.create_task(c.client.delete("a"))
    retry = asyncio.create_task(c.client.post("a/reconnect"))
    await asyncio.sleep(0)
    c.release.set()
    _, removed, retried = await asyncio.gather(first, remove, retry)
    assert removed.json() == {}
    assert retried.json() == {"connected": False, "error": "not found"}
    assert "a" not in c.manager.configured_names()
    assert not c.live and not c.manager.connections and not c.manager.tools


async def test_different_connectors_can_reconnect_together(connectors):
    c = connectors
    tasks = [asyncio.create_task(c.client.post(f"{name}/reconnect")) for name in ("a", "b")]
    try:
        for event in c.started.values():
            await asyncio.wait_for(event.wait(), 2)
    finally:
        c.release.set()
        await asyncio.gather(*tasks)
    assert set(c.manager.connections) == {"a", "b"}


async def test_stale_callbacks_before_and_during_retry_are_superseded(connectors):
    c = connectors
    retry = asyncio.create_task(c.client.post("a/reconnect"))
    c.manager.reconnect_stale_connector("a")
    await asyncio.wait_for(c.started["a"].wait(), 2)
    c.manager.reconnect_stale_connector("a")
    c.release.set()
    await retry
    await asyncio.gather(*c.manager.sign_in_tasks)
    assert c.calls == ["a"]


async def test_late_failure_from_replaced_connection_is_ignored(connectors):
    c = connectors
    c.release.set()
    assert (await c.client.post("a/reconnect")).json()["connected"]
    previous = c.manager.reconnect_stale_connector
    assert (await c.client.post("a/reconnect")).json()["connected"]
    previous("a")
    await asyncio.gather(*c.manager.sign_in_tasks)
    assert c.calls == ["a", "a"]
    c.manager.reconnect_stale_connector("a")
    await asyncio.gather(*c.manager.sign_in_tasks)
    assert c.calls == ["a", "a", "a"]
    assert c.live == [c.manager.connections["a"]]


async def test_stale_task_skips_retry_that_finished_before_it_ran(connectors):
    c = connectors
    c.release.set()
    c.manager.reconnect_stale_connector("a")
    assert (await c.client.post("a/reconnect")).json()["connected"]
    await asyncio.gather(*c.manager.sign_in_tasks)
    assert c.calls == ["a"]

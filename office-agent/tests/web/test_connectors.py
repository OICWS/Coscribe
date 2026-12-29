# ruff: noqa: E402
"""Web tests: the connector routes (/api/mcp/*) and their sign-in."""

import asyncio
import contextlib
import json
import socket
import stat
import sys
import threading
import time
from collections.abc import AsyncIterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("langgraph", reason="needs the langgraph_spike extra installed")

from dotenv import dotenv_values
from langchain_core.messages import (
    AIMessage,
)

from coscribe.runtime.secrets import service_name
from coscribe.runtime_lg import mcp as lg_mcp
from coscribe.tools import name_of
from coscribe.web import app as web_app
from coscribe.web.connector_manager import ConnectorManager
from coscribe.web.routes import skills as skills_routes

from .helpers import (
    FakeToolCallingChatModel,
    _client_lg,
    _install_fake_keyring,
    _receive_until,
    _settings,
    _tool_call,
    _wait_until,
)


def test_get_mcp_catalog_returns_curated_entries(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        response = client.get("/api/mcp/catalog")

    assert response.status_code == 200
    entries = response.json()
    names = {entry["name"] for entry in entries}
    assert {"canva", "notion", "miro", "monday", "atlassian", "clickup", "zapier"} <= names
    assert "playwright" not in names
    # What coscribe already covers itself (reading pages, memory, the
    # date) isn't offered as a connector, nor is anything that can't be
    # signed in to with one click (a local install, or an app someone must
    # register or approve first).
    left_out = {"fetch", "memory", "sequential-thinking", "time", "slack", "office365", "dropbox"}
    assert not names & left_out
    for entry in entries:
        assert entry["server_url"].startswith("https://")
        assert not {"command", "args", "env", "needs_config"} & entry.keys()
        assert entry["category"] and entry["about"]
        assert len(set(entry.get("tools", []))) == len(entry.get("tools", []))
        assert all(link["url"].startswith("https://") for link in entry.get("links", []))
    # Public documentation servers need no sign-in; every other one signs in.
    public = {e["name"] for e in entries if "auth" not in e}
    assert public == {"mslearn", "huggingface", "cloudflare", "exa"}
    assert all(e["auth"] == "oauth" for e in entries if e["name"] not in public)


def test_every_catalog_connector_has_its_own_icon() -> None:
    from coscribe.web.connector_catalog import MCP_CATALOG

    icons = Path(__file__).parent.parent.parent / "frontend" / "src" / "assets" / "connectors"
    have = {p.stem for p in icons.iterdir()}
    assert {entry["name"] for entry in MCP_CATALOG} <= have


def test_the_catalog_lists_the_tools_a_connector_reported_when_it_was_connected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The maker's documentation lists 46 Canva tools and the live server 48,
    and some services list none: what the service said wins, and is kept."""
    from coscribe.runtime_lg import mcp as lg_mcp
    from tests.oauth_mcp_server import running_oauth_mcp_server

    real_connect = lg_mcp.connect_one_mcp_server_lg
    monkeypatch.delenv("COSCRIBE_MCP_CONFIG_PATH", raising=False)
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("", encoding="utf-8")
    with (
        running_oauth_mcp_server() as server,
        _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client,
    ):
        monkeypatch.setattr(lg_mcp, "connect_one_mcp_server_lg", real_connect)
        opened: list[str] = []
        monkeypatch.setattr("webbrowser.open", _sign_in_like_a_browser(client, opened))
        before = {e["name"]: e for e in client.get("/api/mcp/catalog").json()}["canva"]
        assert before["tools_from"] == "docs" and len(before["tools"]) == 46

        client.post(
            "/api/mcp/servers",
            json={"name": "canva", "server_url": server.mcp_url, "auth": "oauth"},
        )
        _wait_until(lambda: client.get("/api/mcp/servers").json()["canva"]["connected"])
        after = {e["name"]: e for e in client.get("/api/mcp/catalog").json()}["canva"]
        assert after["tools"] == ["whoami"] and after["tools_from"] == "service"

        client.delete("/api/mcp/servers/canva")
        kept = {e["name"]: e for e in client.get("/api/mcp/catalog").json()}["canva"]
        assert kept["tools"] == ["whoami"]


def test_post_mcp_server_persists_config_and_sets_env_var_when_unset(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Same real-os.environ-pollution risk as test_web.py's identical test --
    # see that test's comment for the full explanation. create_app_lg's own
    # load_dotenv(".env") call is the culprit here too.
    monkeypatch.delenv("COSCRIBE_MCP_CONFIG_PATH", raising=False)
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("", encoding="utf-8")
    fake_model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        response = client.post(
            "/api/mcp/servers",
            json={"name": "fetch", "command": "uvx", "args": ["mcp-server-fetch"]},
        )

        assert response.status_code == 200
        # connect_one_mcp_server_lg is stubbed to [] by _client_lg -- "saved
        # but didn't connect live" -- see the dedicated splice-in test below
        # for the case where it actually returns tools.
        assert response.json() == {"rejected": {}, "connected": False, "error": None}

        mcp_config = json.loads((tmp_path / "mcp.json").read_text(encoding="utf-8"))
        assert mcp_config["mcpServers"]["fetch"]["command"] == "uvx"
        assert dotenv_values(tmp_path / ".env")["COSCRIBE_MCP_CONFIG_PATH"] == str(
            tmp_path / "mcp.json"
        )

        servers = client.get("/api/mcp/servers").json()
        assert servers == {
            "fetch": {
                "command": "uvx",
                "args": ["mcp-server-fetch"],
                "masked_env": {},
                "connected": False,
                "secret_error": None,
                "tools": [],
            }
        }


def test_post_mcp_server_reconnect_retries_a_previously_failed_add(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Regression test for a real gap: once a server is added (`isAdded`
    true), the Connectors panel had no way to replay a failed connect --
    only Remove + re-add, which also throws away the saved config.
    /reconnect re-runs connect_one_mcp_server_lg against the *same*
    persisted config, so a connector that failed once (e.g. a timeout,
    a stale npm cache) can be retried without deleting it first."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("", encoding="utf-8")
    config_path = tmp_path / "mcp.json"
    fake_model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake_model, mcp_config_path=config_path) as client:
        # connect_one_mcp_server_lg is stubbed to [] by _client_lg -- saved
        # but not connected, same as the first attempt failing.
        add_response = client.post(
            "/api/mcp/servers",
            json={"name": "fetch", "command": "uvx", "args": ["mcp-server-fetch"]},
        )
        assert add_response.json() == {"rejected": {}, "connected": False, "error": None}

        # Simulates the underlying problem being resolved before the retry
        # (e.g. the user installed uv) -- this time connect succeeds.
        class _FakeConnection:
            async def close(self) -> None:
                pass

        async def _fake_connect_succeeds(
            name: str, config: Any, *args: Any, **kwargs: Any
        ) -> tuple[list[Any], Any, None]:
            from coscribe.runtime import tool_metadata

            def _tool(x: str = "") -> str:
                """fake"""
                return x

            _tool.__name__ = "fetch__tool"
            tool_metadata(_tool, risk_category="READ", category="mcp:fetch")
            return [_tool], _FakeConnection(), None

        monkeypatch.setattr(lg_mcp, "connect_one_mcp_server_lg", _fake_connect_succeeds)

        reconnect_response = client.post("/api/mcp/servers/fetch/reconnect")
        assert reconnect_response.json() == {"connected": True, "error": None}

        servers = client.get("/api/mcp/servers").json()
        assert servers["fetch"]["connected"] is True
        # The persisted config itself is untouched by a reconnect -- only
        # bump-version is allowed to rewrite mcp.json.
        mcp_config = json.loads(config_path.read_text(encoding="utf-8"))
        assert mcp_config["mcpServers"]["fetch"]["command"] == "uvx"


def test_post_mcp_server_reconnect_reports_not_found_for_an_unconfigured_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("", encoding="utf-8")
    fake_model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        response = client.post("/api/mcp/servers/does-not-exist/reconnect")
        assert response.json() == {"error": "not found", "connected": False}


def test_get_mcp_servers_connected_reflects_a_real_live_connection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """connected must be a live signal (ConnectorManager's connections
    registry), not just "is it in mcp.json" -- add one server that stubs a
    successful connect and one that doesn't, and check GET /api/mcp/servers
    tells them apart."""

    class _FakeConnection:
        async def close(self) -> None:
            pass

    async def _fake_connect_returns_a_tool(
        name: str, config: Any, *args: Any, **kwargs: Any
    ) -> tuple[list[Any], Any, None]:
        from coscribe.runtime import tool_metadata

        def _tool(x: str = "") -> str:
            """fake"""
            return x

        _tool.__name__ = f"{name}__tool"
        tool_metadata(_tool, risk_category="READ", category=f"mcp:{name}")
        return [_tool], _FakeConnection(), None

    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("", encoding="utf-8")
    fake_model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        # Stubbed to [] by _client_lg's own default -- never actually connects.
        client.post("/api/mcp/servers", json={"name": "flaky", "command": "uvx", "args": ["x"]})

        monkeypatch.setattr(lg_mcp, "connect_one_mcp_server_lg", _fake_connect_returns_a_tool)
        client.post("/api/mcp/servers", json={"name": "healthy", "command": "uvx", "args": ["y"]})

        servers = client.get("/api/mcp/servers").json()

    assert servers["flaky"]["connected"] is False
    assert servers["healthy"]["connected"] is True


def test_post_mcp_server_accepts_a_remote_server_url(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Settings > Connectors > Add > Add manually > Remote -- the frontend
    # form this backs was new work, not just a UI reskin: validate_mcp_
    # config (tools/mcp.py) already handled server_url/headers, but
    # POST /api/mcp/servers's own MCPServerUpdate model only ever accepted
    # command/args/env until now.
    monkeypatch.delenv("COSCRIBE_MCP_CONFIG_PATH", raising=False)
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("", encoding="utf-8")
    fake_model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        response = client.post(
            "/api/mcp/servers",
            json={
                "name": "remote-thing",
                "server_url": "https://example.com/mcp",
                "headers": {"Authorization": "Bearer token"},
            },
        )
        assert response.status_code == 200
        assert response.json()["rejected"] == {}

        mcp_config = json.loads((tmp_path / "mcp.json").read_text(encoding="utf-8"))
        assert mcp_config["mcpServers"]["remote-thing"]["server_url"] == "https://example.com/mcp"

        servers = client.get("/api/mcp/servers").json()
        assert servers["remote-thing"]["server_url"] == "https://example.com/mcp"
        assert servers["remote-thing"]["masked_headers"]["Authorization"].endswith("oken")

        client.delete("/api/mcp/servers/remote-thing")


def test_post_mcp_server_stores_headers_via_keyring_when_available(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Same guarantee as the identical env-var test above, for a remote
    # server's headers instead of a local server's env.
    fake_keyring = _install_fake_keyring(monkeypatch)
    monkeypatch.delenv("COSCRIBE_MCP_CONFIG_PATH", raising=False)
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("", encoding="utf-8")
    fake_model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        client.post(
            "/api/mcp/servers",
            json={
                "name": "remote-secret",
                "server_url": "https://example.com/mcp",
                "headers": {"Authorization": "Bearer real-secret"},
            },
        )

        raw = json.loads((tmp_path / "mcp.json").read_text(encoding="utf-8"))
        assert raw["mcpServers"]["remote-secret"]["headers"] == {
            "Authorization": {"keyring_ref": "mcp:remote-secret:headers:Authorization"}
        }
        assert (
            fake_keyring.store[(service_name(), "mcp:remote-secret:headers:Authorization")]
            == "Bearer real-secret"
        )
        assert "real-secret" not in json.dumps(raw)

        client.delete("/api/mcp/servers/remote-secret")

    assert (service_name(), "mcp:remote-secret:headers:Authorization") not in fake_keyring.store


def test_post_mcp_server_rejects_a_server_url_without_https(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("", encoding="utf-8")
    fake_model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        response = client.post(
            "/api/mcp/servers",
            json={"name": "bad-remote", "server_url": "ftp://example.com"},
        )

    assert response.status_code == 200
    assert "bad-remote" in response.json()["rejected"]


def test_lifespan_backgrounds_a_slow_mcp_connect_instead_of_blocking_startup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Regression test for a real, user-reported bug: lifespan() used to
    `await connect_mcp_tools_lg(...)` directly, so the whole app -- not
    just one connector's own tools -- didn't start serving *anything*
    until every configured MCP server finished connecting. A slow one (a
    real Playwright launch is the worst case) meant a repeatable
    multi-minute wait on every single cold start, every time, regardless
    of which desktop shell was used. Fixed by bounding that wait
    (MCP_STARTUP_TIMEOUT_SECONDS) and letting a still-connecting server
    finish in the background instead, splicing its tools in once ready --
    the exact mechanism a live mid-conversation connector-add already
    uses (see test_post_mcp_server_splices_tools_into_both_new_and_
    already_open_sessions right below). Proves both halves: a session
    opens while the slow connect is still unfinished, and that same session
    picks up the tool once the background connect completes, with no
    reconnect needed."""
    from coscribe.runtime import tool_metadata

    def _fake_tool_fn(x: str = "") -> str:
        """A fake MCP tool for this test."""
        return f"fetched:{x}"

    _fake_tool_fn.__name__ = "fetch__fetch_url"
    tool_metadata(_fake_tool_fn, risk_category="READ", category="mcp:fetch")

    class _FakeConnection:
        async def close(self) -> None:
            pass

    # The connect finishes only when the test releases it, so "the session
    # opened before the connect finished" is a fact to check, not a race
    # against how fast this machine opens a session. The wait's limit only
    # frees the thread if the test fails first, so it is far longer than a
    # loaded runner takes to start the app and open the session.
    release = threading.Event()
    finished = threading.Event()

    async def _slow_connect_mcp_tools_lg(
        config_path: Path, *args: Any, **kwargs: Any
    ) -> tuple[list[Any], dict[str, Any]]:
        await asyncio.to_thread(release.wait, 120)
        finished.set()
        return [_fake_tool_fn], {"fetch": _FakeConnection()}

    monkeypatch.setattr(web_app, "MCP_STARTUP_TIMEOUT_SECONDS", 0.05)
    monkeypatch.setattr(lg_mcp, "connect_mcp_tools_lg", _slow_connect_mcp_tools_lg)

    config_path = tmp_path / "mcp.json"
    config_path.write_text(
        json.dumps({"mcpServers": {"fetch": {"command": "uvx", "args": ["mcp-server-fetch"]}}}),
        encoding="utf-8",
    )
    call = _tool_call("call_1", "fetch__fetch_url", {"x": "hi"})
    fake_model = FakeToolCallingChatModel(
        responses=[AIMessage(content="", tool_calls=[call]), AIMessage(content="done")]
    )
    with _client_lg(tmp_path, monkeypatch, fake_model, mcp_config_path=config_path) as client:
        with client.websocket_connect("/ws/t_startup_bg") as ws:
            ws.receive_json()  # state
            ws.receive_json()  # history
        assert not finished.is_set()

        release.set()
        assert finished.wait(10)
        # Splicing the tools into open sessions follows right after.
        time.sleep(0.5)

        with client.websocket_connect("/ws/t_startup_bg") as ws:
            state = ws.receive_json()
            ws.receive_json()  # history
            ws.send_json({"type": "user_message", "text": "fetch hi"})
            messages = _receive_until(ws, "tasks_changed")

    tool_result = next(m for m in messages if m["type"] == "tool_result")
    assert tool_result["tool_name"] == "fetch__fetch_url"
    assert tool_result["result"] == "fetched:hi"
    # The page counts a connector's calls as "used N tools" by this list.
    assert state["connector_tools"] == ["fetch__fetch_url"]


def test_a_conversation_waits_for_a_connector_still_connecting_and_uses_it_next_turn(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A startup connect outlasting its wait: WaitForMcpServers waits for it, and the turn that
    follows has the connector's tool."""
    from coscribe.conversation import connector_wait
    from coscribe.runtime import tool_metadata

    def _fake_tool_fn(x: str = "") -> str:
        """A fake MCP tool for this test."""
        return f"fetched:{x}"

    _fake_tool_fn.__name__ = "fetch__fetch_url"
    tool_metadata(_fake_tool_fn, risk_category="READ", category="mcp:fetch")

    class _FakeConnection:
        async def close(self) -> None:
            pass

    release = threading.Event()

    async def _slow_connect_mcp_tools_lg(
        config_path: Path, *args: Any, **kwargs: Any
    ) -> tuple[list[Any], dict[str, Any]]:
        await asyncio.to_thread(release.wait, 120)
        return [_fake_tool_fn], {"fetch": _FakeConnection()}

    real_sleep = asyncio.sleep

    async def _sleep(seconds: float) -> None:
        # The connect finishes once the tool is waiting, never before it looked.
        release.set()
        await real_sleep(0.05)

    monkeypatch.setattr(web_app, "MCP_STARTUP_TIMEOUT_SECONDS", 0.05)
    monkeypatch.setattr(lg_mcp, "connect_mcp_tools_lg", _slow_connect_mcp_tools_lg)
    monkeypatch.setattr(connector_wait, "asyncio", type("A", (), {"sleep": staticmethod(_sleep)}))

    config_path = tmp_path / "mcp.json"
    config_path.write_text(
        json.dumps({"mcpServers": {"fetch": {"command": "uvx", "args": ["mcp-server-fetch"]}}}),
        encoding="utf-8",
    )
    wait = _tool_call("call_w", "WaitForMcpServers", {"timeout_seconds": 30})
    fetch = _tool_call("call_f", "fetch__fetch_url", {"x": "hi"})
    fake_model = FakeToolCallingChatModel(
        responses=[
            AIMessage(content="", tool_calls=[wait]),
            AIMessage(content="I'll carry on once it's loaded."),
            AIMessage(content="", tool_calls=[fetch]),
            AIMessage(content="done"),
        ]
    )
    with _client_lg(tmp_path, monkeypatch, fake_model, mcp_config_path=config_path) as client:
        with client.websocket_connect("/ws/t_wait_connectors") as ws:
            ws.receive_json()  # state
            ws.receive_json()  # history
            ws.send_json({"type": "user_message", "text": "fetch hi"})
            results = []
            for _ in range(200):
                message = ws.receive_json()
                if message["type"] == "tool_result":
                    results.append(message)
                if len(results) == 2:
                    break

    waited = results[0]["result"]
    assert waited["ready"] == ["fetch"] and waited["still_connecting"] == []
    assert (results[1]["tool_name"], results[1]["result"]) == ("fetch__fetch_url", "fetched:hi")


def test_post_mcp_server_splices_tools_into_both_new_and_already_open_sessions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Regression test for a real, live-reported bug: a user enabled a
    connector mid-conversation and it had no effect on that same,
    already-open thread -- only a brand-new thread picked it up (matching
    what used to be the deliberate, documented gap in app.py's module
    docstring). Fixed via ChatSessionLG.refresh_extra_tools +
    _refresh_all_sessions_extra_tools, called after add/remove/bump-version
    below. This drives the "before" thread's ChatSessionLG into existence
    *before* the connector is added, then proves its *same* thread_id
    picks up the freshly-spliced tool on its very next message -- not just
    that a brand-new "after" thread does (also checked, same as before).
    Behavioral proof both times, not just a config-file check: has each
    session's model actually call the tool and confirms it executes (a
    real BaseTool the compiled graph genuinely knows about), not just that
    /api/mcp/servers reflects it."""
    from coscribe.runtime import tool_metadata

    def _fake_tool_fn(x: str = "") -> str:
        """A fake MCP tool for this test."""
        return f"fetched:{x}"

    _fake_tool_fn.__name__ = "fetch__fetch_url"
    tool_metadata(_fake_tool_fn, risk_category="READ", category="mcp:fetch")

    class _FakeConnection:
        async def close(self) -> None:
            pass

    async def _fake_connect_returns_a_tool(
        name: str, config: Any, *args: Any, **kwargs: Any
    ) -> tuple[list[Any], Any, None]:
        return [_fake_tool_fn], _FakeConnection(), None

    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("", encoding="utf-8")
    call = _tool_call("call_1", "fetch__fetch_url", {"x": "hi"})
    fake_model = FakeToolCallingChatModel(
        responses=[
            AIMessage(content="", tool_calls=[call]),
            AIMessage(content="done"),
            AIMessage(content="", tool_calls=[call]),
            AIMessage(content="done"),
        ]
    )
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        # Opened *before* the connector is added -- forces ChatSessionLG's
        # thread-a graph to be built with no "fetch" tool at all, so
        # picking it up below can only be explained by refresh_extra_tools,
        # not by the tool having been there all along.
        with client.websocket_connect("/ws/before") as ws:
            ws.receive_json()  # state
            ws.receive_json()  # history

        # Must be set *after* entering _client_lg -- its own body sets a
        # default stub for this same name on entry, which would otherwise
        # overwrite this one (bit me once already; see the surrounding
        # comment in _client_lg for why the default exists at all).
        monkeypatch.setattr(lg_mcp, "connect_one_mcp_server_lg", _fake_connect_returns_a_tool)
        response = client.post(
            "/api/mcp/servers",
            json={"name": "fetch", "command": "uvx", "args": ["mcp-server-fetch"]},
        )
        assert response.json() == {"rejected": {}, "connected": True, "error": None}

        with client.websocket_connect("/ws/before") as ws:
            ws.receive_json()  # state
            ws.receive_json()  # history
            ws.send_json({"type": "user_message", "text": "fetch hi"})
            before_messages = _receive_until(ws, "tasks_changed")

        with client.websocket_connect("/ws/after") as ws:
            ws.receive_json()  # state
            ws.receive_json()  # history
            ws.send_json({"type": "user_message", "text": "fetch hi"})
            after_messages = _receive_until(ws, "tasks_changed")

    for messages in (before_messages, after_messages):
        tool_result = next(m for m in messages if m["type"] == "tool_result")
        assert tool_result["tool_name"] == "fetch__fetch_url"
        assert tool_result["result"] == "fetched:hi"


def test_a_connector_change_rebuilds_an_open_conversation_only_when_it_is_next_used(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coscribe.conversation import ChatSessionLG
    from coscribe.runtime import tool_metadata

    def _fake_tool_fn(x: str = "") -> str:
        """A fake MCP tool for this test."""
        return f"fetched:{x}"

    _fake_tool_fn.__name__ = "fetch__fetch_url"
    tool_metadata(_fake_tool_fn, risk_category="READ", category="mcp:fetch")

    class _FakeConnection:
        async def close(self) -> None:
            pass

    async def _connect(name: str, config: Any, *args: Any, **kwargs: Any) -> Any:
        return [_fake_tool_fn], _FakeConnection(), None

    builds: list[str] = []
    build = ChatSessionLG._build_lg_agent

    def _counted(self: Any, *args: Any) -> Any:
        builds.append(self.thread_id)
        return build(self, *args)

    monkeypatch.setattr(ChatSessionLG, "_build_lg_agent", _counted)
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("", encoding="utf-8")
    fake_model = FakeToolCallingChatModel(responses=[AIMessage(content="ok")])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        for thread in ("one", "two"):
            with client.websocket_connect(f"/ws/{thread}") as ws:
                ws.receive_json()  # state
                ws.receive_json()  # history
        builds.clear()
        monkeypatch.setattr(lg_mcp, "connect_one_mcp_server_lg", _connect)
        client.post("/api/mcp/servers", json={"name": "fetch", "command": "uvx", "args": []})
        assert builds == []

        with client.websocket_connect("/ws/one") as ws:
            state = ws.receive_json()
            ws.receive_json()  # history
    assert builds == ["one"]
    assert state["connector_tools"] == ["fetch__fetch_url"]


def test_delete_mcp_server_removes_only_that_entry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config_path = tmp_path / "mcp.json"
    config_path.write_text(
        json.dumps(
            {
                "mcpServers": {
                    "fetch": {"command": "uvx", "args": ["mcp-server-fetch"]},
                    "fs": {"command": "npx", "args": ["fs-server"]},
                }
            }
        ),
        encoding="utf-8",
    )
    fake_model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake_model, mcp_config_path=config_path) as client:
        response = client.delete("/api/mcp/servers/fetch")

    assert response.status_code == 200
    remaining = json.loads(config_path.read_text(encoding="utf-8"))
    assert set(remaining["mcpServers"]) == {"fs"}


def test_get_providers_catalog_returns_curated_entries(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        response = client.get("/api/providers/catalog")

    assert response.status_code == 200
    entries = {entry["name"]: entry for entry in response.json()}
    assert entries["anthropic"]["builtin"] is True
    assert entries["deepseek"]["builtin"] is False
    # The Providers page shows every entry by its title and links to where a key is made.
    for entry in entries.values():
        assert entry["title"]
        assert entry["key_url"].startswith("https://")
    # A third-party lineup is never guessed (see PROVIDER_CATALOG).
    assert all(e["default_model"] == "" for e in entries.values() if not e["builtin"])


def test_providers_catalog_includes_a_local_ollama_preset(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """coscribe's whole pitch is local-first, but until now the provider
    catalog only offered cloud presets (deepseek/kimi/glm) -- no one-click
    entry for a fully offline model runtime. Ollama's own OpenAI-compatible
    server never checks the Authorization header, so unlike every other
    catalog entry its api_key is a placeholder, not a real secret; proves
    the round trip still works end to end with one anyway, since
    add_provider (unconditionally) and the frontend form both still
    require a non-blank value regardless of whether the provider itself
    cares."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("", encoding="utf-8")
    fake_model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        catalog = {entry["name"]: entry for entry in client.get("/api/providers/catalog").json()}
        assert catalog["ollama"]["builtin"] is False
        assert catalog["ollama"]["base_url"] == "http://localhost:11434/v1"

        response = client.post(
            "/api/providers",
            json={
                "name": "ollama",
                "base_url": catalog["ollama"]["base_url"],
                "api_key": "ollama",
                "default_model": "qwen2.5",
            },
        )
        assert response.status_code == 200
        assert response.json() == {"restart_required": False, "rejected": {}}

        providers = client.get("/api/providers").json()
        assert providers["ollama"]["base_url"] == "http://localhost:11434/v1"
        assert providers["ollama"]["default_model"] == "qwen2.5"


def test_post_mcp_server_stores_env_via_keyring_when_available(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_keyring = _install_fake_keyring(monkeypatch)
    monkeypatch.delenv("COSCRIBE_MCP_CONFIG_PATH", raising=False)
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("", encoding="utf-8")
    fake_model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        client.post(
            "/api/mcp/servers",
            json={
                "name": "github-local",
                "command": "docker",
                "args": ["run", "github-mcp-server"],
                "env": {"GITHUB_TOKEN": "ghp_real_token"},
            },
        )

        raw = json.loads((tmp_path / "mcp.json").read_text(encoding="utf-8"))
        assert raw["mcpServers"]["github-local"]["env"] == {
            "GITHUB_TOKEN": {"keyring_ref": "mcp:github-local:env:GITHUB_TOKEN"}
        }
        assert (
            fake_keyring.store[(service_name(), "mcp:github-local:env:GITHUB_TOKEN")]
            == "ghp_real_token"
        )

        servers = client.get("/api/mcp/servers").json()
        assert servers["github-local"]["masked_env"]["GITHUB_TOKEN"].endswith("ken")

        client.delete("/api/mcp/servers/github-local")

    assert (service_name(), "mcp:github-local:env:GITHUB_TOKEN") not in fake_keyring.store


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX mode bits")
def test_mcp_json_file_gets_owner_only_permissions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("COSCRIBE_MCP_CONFIG_PATH", raising=False)
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("", encoding="utf-8")
    fake_model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        client.post(
            "/api/mcp/servers",
            json={"name": "fetch", "command": "uvx", "args": ["mcp-server-fetch"]},
        )

    assert stat.S_IMODE((tmp_path / "mcp.json").stat().st_mode) == 0o600


def test_skill_plugins_can_be_previewed_then_added_and_list_no_connectors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coscribe.tools import skill_catalog

    from ..test_skill_catalog import _plugin_catalog

    catalog, served = _plugin_catalog()
    catalog["plugins"][0].update(
        title="Pl",
        author="A",
        version="1.0",
        description="d",
        license="Apache-2.0",
        updated="2026-01-01",
        connectors=[
            {"name": "notion", "url": "https://mcp.notion.com/mcp/"},
            {"name": "odd", "url": "https://example.invalid/mcp"},
        ],
    )
    monkeypatch.setattr(skill_catalog, "load_catalog", lambda: catalog)
    monkeypatch.setattr(skills_routes, "load_catalog", lambda: catalog)
    monkeypatch.setattr(skill_catalog, "_download", served.__getitem__)
    skill_catalog._preview_cache.clear()
    fake_model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        listed = client.get("/api/skills/plugins").json()
        detail = client.get("/api/skills/plugins/pl").json()
        preview = client.get("/api/skills/plugins/pl/files/skills/one/SKILL.md")
        outside = client.get("/api/skills/plugins/pl/files/../x")
        unknown = client.get("/api/skills/plugins/nope")
        added = client.post("/api/skills/plugins/pl")
        after = client.get("/api/skills/plugins").json()

    assert [(p["id"], p["added"]) for p in listed] == [("pl", 0)]
    assert "connectors" not in detail
    assert detail["files"] == ["skills/one/SKILL.md", "skills/two/SKILL.md"]
    assert preview.json()["content"].endswith("one")
    assert outside.status_code == 404 and unknown.status_code == 404
    assert added.json() == {"added": ["one", "two"]}
    assert after[0]["added"] == 2


def test_connector_tool_permissions_change_what_a_conversation_may_do_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from langchain_core.tools import StructuredTool

    from coscribe.runtime import tool_metadata

    def _make(name: str, read_only: bool) -> Any:
        def run(x: str = "") -> str:
            return f"{name}:{x}"

        tool = StructuredTool.from_function(
            run, name=name, description=f"{name}. More.", metadata={"readOnlyHint": read_only}
        )
        tool_metadata(tool, risk_category="EXTERNAL", category="mcp:notes")
        return tool

    tools = [_make("notes_read", True), _make("notes_delete", False)]

    class _FakeConnection:
        async def close(self) -> None:
            pass

    async def _connect(
        name: str, config: Any, *args: Any, **kwargs: Any
    ) -> tuple[list[Any], Any, None]:
        return tools, _FakeConnection(), None

    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("", encoding="utf-8")
    read = _tool_call("r1", "notes_read", {"x": "a"})
    fake_model = FakeToolCallingChatModel(
        responses=[
            AIMessage(content="", tool_calls=[read]),
            AIMessage(content="done"),
            AIMessage(content="", tool_calls=[read]),
            AIMessage(content="done"),
        ]
    )
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        monkeypatch.setattr(lg_mcp, "connect_one_mcp_server_lg", _connect)
        client.post("/api/mcp/servers", json={"name": "notes", "command": "npx", "args": ["n"]})

        listed = client.get("/api/mcp/servers").json()["notes"]["tools"]
        assert "input_schema" not in listed[0] and "More." not in listed[0]["description"]
        detail = client.get("/api/mcp/servers/notes/tool", params={"tool": "notes_read"}).json()
        assert detail["name"] == "read"
        assert detail["description"] == "notes_read. More."
        assert detail["input_schema"]["properties"]["x"]["type"] == "string"
        assert client.get("/api/mcp/servers/other/tool?tool=notes_read").status_code == 404
        assert client.get("/api/mcp/servers/notes/tool?tool=missing").status_code == 404
        with client.websocket_connect("/ws/t_perm_ask") as ws:
            ws.receive_json()
            ws.receive_json()
            ws.send_json({"type": "user_message", "text": "read"})
            asked = _receive_until(ws, "approval_required")[-1]
            ws.send_json({"type": "approval_response", "id": asked["id"], "approved": True})
            _receive_until(ws, "tasks_changed")

        saved = client.put(
            "/api/mcp/servers/notes/permissions",
            json={"tools": {"notes_read": "allow", "notes_delete": "block"}},
        )
        with client.websocket_connect("/ws/t_perm_ask") as ws:
            ws.receive_json()
            ws.receive_json()
            ws.send_json({"type": "user_message", "text": "read again"})
            allowed = _receive_until(ws, "tasks_changed")
        tool_names = [t["name"] for t in client.get("/api/tools").json()["tools"]]
        refused = client.put(
            "/api/mcp/servers/notes/permissions", json={"tools": {"notes_read": "never"}}
        )

    assert [(t["name"], t["title"], t["read_only"], t["policy"]) for t in listed] == [
        ("notes_read", "Read", True, "ask"),
        ("notes_delete", "Delete", False, "ask"),
    ]
    assert asked["tool_name"] == "notes_read"
    assert saved.json() == {"tools": {"notes_read": "allow", "notes_delete": "block"}}
    assert not any(m["type"] == "approval_required" for m in allowed)
    assert next(m for m in allowed if m["type"] == "tool_result")["result"] == "notes_read:a"
    assert "notes_read" in tool_names and "notes_delete" not in tool_names
    assert refused.status_code == 422


# -- Connectors that sign in through the browser -------------------------------


def _sign_in_like_a_browser(client: Any, opened: list[str], approve: bool = True) -> Any:
    """What webbrowser.open does in a test: follow the provider's sign-in
    page, which redirects back to coscribe, and visit that address as the
    browser would."""
    from urllib.parse import parse_qs, urlparse

    import httpx

    def open_page(url: str) -> None:
        opened.append(url)

        def visit() -> None:
            location = httpx.get(url, follow_redirects=False).headers["location"]
            if not approve:
                state = parse_qs(urlparse(location).query)["state"][0]
                location = f"{location.split('?')[0]}?error=access_denied&state={state}"
            if location.startswith("http://localhost:"):
                httpx.get(location)
            else:
                client.get(location.replace("http://testserver", ""))

        threading.Thread(target=visit, daemon=True).start()

    return open_page


def _use_callback_port(monkeypatch: pytest.MonkeyPatch, port: int) -> None:
    """Moves the registered-app sign-in callback off its fixed product port.

    Every pytest worker, and any coscribe running on the machine, would share
    the fixed one, and one test's listener would be another's busy port. The
    redirect address is copied into the route modules at import, so each copy
    is replaced."""
    from coscribe.runtime_lg import mcp_oauth
    from coscribe.web.routes.connectors import _shared, oauth_apps

    redirect = f"http://localhost:{port}{mcp_oauth.CALLBACK_PATH}"
    monkeypatch.setattr(mcp_oauth, "CALLBACK_PORT", port)
    for module in (mcp_oauth, _shared, oauth_apps):
        monkeypatch.setattr(module, "APP_REDIRECT_URI", redirect)


def _unused_port() -> int:
    # The product binds the callback port itself, so the port can only be
    # picked here, not held; the gap until that bind is the one a sign-in has.
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@contextlib.contextmanager
def _oauth_connector_client(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    with_tool: bool = True,
    callback_port: int | None = None,
) -> Any:
    """A running app, a running OAuth MCP server, and a "browser" that
    approves every sign-in; yields (client, server, opened pages)."""
    from coscribe.runtime_lg import mcp as lg_mcp
    from tests.oauth_mcp_server import running_oauth_mcp_server

    _use_callback_port(monkeypatch, callback_port or _unused_port())
    real_connect = lg_mcp.connect_one_mcp_server_lg
    monkeypatch.delenv("COSCRIBE_MCP_CONFIG_PATH", raising=False)
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("", encoding="utf-8")
    with (
        running_oauth_mcp_server(with_tool) as server,
        _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client,
    ):
        monkeypatch.setattr(lg_mcp, "connect_one_mcp_server_lg", real_connect)
        opened: list[str] = []
        monkeypatch.setattr("webbrowser.open", _sign_in_like_a_browser(client, opened))
        yield client, server, opened


def _add_oauth_connector(client: Any, server: Any) -> dict[str, Any]:
    response = client.post(
        "/api/mcp/servers",
        json={"name": "docs", "server_url": server.mcp_url, "auth": "oauth"},
    )
    assert response.status_code == 200
    result: dict[str, Any] = response.json()
    return result


def test_an_oauth_connector_signs_in_through_the_browser_and_keeps_the_sign_in(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with _oauth_connector_client(tmp_path, monkeypatch) as (client, server, opened):
        result = _add_oauth_connector(client, server)

        assert result["connected"] is False
        assert result["signin"]["url"].startswith(f"{server.url}/authorize?")
        assert opened == [result["signin"]["url"]]
        _wait_until(lambda: client.get("/api/mcp/servers").json()["docs"]["connected"])

        info = client.get("/api/mcp/servers").json()["docs"]
        assert info["auth"] == "oauth" and info["signin"] is None
        assert [t["name"] for t in info["tools"]] == ["docs_whoami"]
        # No secret in the connector list, and only the choice of OAuth in mcp.json.
        assert json.loads((tmp_path / "mcp.json").read_text())["mcpServers"]["docs"] == {
            "server_url": server.mcp_url,
            "auth": "oauth",
        }
        assert server.provider.registrations == 1

        # A restart: the saved sign-in is used, no browser opens.
        reconnected = client.post("/api/mcp/servers/docs/reconnect").json()
        assert reconnected["connected"] is True and len(opened) == 1
        assert server.provider.registrations == 1


def _register_app(server: Any, client_id: str, secret: str) -> None:
    from mcp.shared.auth import OAuthClientInformationFull
    from pydantic import AnyUrl

    from coscribe.runtime_lg.mcp_oauth import APP_REDIRECT_URI

    server.provider.clients[client_id] = OAuthClientInformationFull(
        client_id=client_id,
        client_secret=secret,
        redirect_uris=[AnyUrl(APP_REDIRECT_URI)],
        token_endpoint_auth_method="client_secret_post",
        grant_types=["authorization_code", "refresh_token"],
        response_types=["code"],
    )


def test_a_connector_with_its_own_registered_app_signs_in_on_the_fixed_port_without_registering(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coscribe.runtime_lg import mcp_oauth

    with _oauth_connector_client(tmp_path, monkeypatch) as (client, server, opened):
        redirect_uri = mcp_oauth.APP_REDIRECT_URI
        _register_app(server, "my-app-id", "my-app-secret")
        refused = client.put("/api/mcp/oauth-apps/acme", json={"client_id": "has space"})
        saved = client.put(
            "/api/mcp/oauth-apps/acme",
            json={"client_id": "my-app-id", "client_secret": "my-app-secret"},
        )
        response = client.post(
            "/api/mcp/servers",
            json={
                "name": "docs",
                "server_url": server.mcp_url,
                "auth": "oauth",
                "oauth_app": "acme",
            },
        )
        _wait_until(lambda: client.get("/api/mcp/servers").json()["docs"]["connected"])
        listed = client.get("/api/mcp/oauth-apps").json()
        exported = client.get("/api/mcp/oauth-apps/acme/export").json()
        client.delete("/api/mcp/oauth-apps/acme")
        after = client.get("/api/mcp/oauth-apps").json()

    assert refused.status_code == 400 and saved.json() == {"saved": "acme"}
    assert response.json()["signin"]["url"].startswith(f"{server.url}/authorize?")
    assert "client_id=my-app-id" in opened[0]
    assert f"redirect_uri={redirect_uri.replace(':', '%3A').replace('/', '%2F')}" in opened[0]
    assert server.provider.registrations == 0
    assert listed == {"saved": ["acme"], "redirect_uri": redirect_uri}
    assert exported == {
        "apps": {"acme": {"client_id": "my-app-id", "client_secret": "my-app-secret"}}
    }
    assert after["saved"] == []


def test_a_connector_that_needs_its_app_says_so_and_a_busy_port_is_explained(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with socket.socket() as squatter:
        squatter.bind(("127.0.0.1", 0))
        squatter.listen()
        port = int(squatter.getsockname()[1])
        with _oauth_connector_client(tmp_path, monkeypatch, callback_port=port) as (
            client,
            server,
            opened,
        ):
            body = {
                "name": "docs",
                "server_url": server.mcp_url,
                "auth": "oauth",
                "oauth_app": "acme",
            }
            missing = client.post("/api/mcp/servers", json=body).json()
            client.put("/api/mcp/oauth-apps/acme", json={"client_id": "x", "client_secret": "y"})
            busy = client.post("/api/mcp/servers", json=body).json()

    assert missing["connected"] is False and "Set up the app" in missing["error"]
    assert busy["connected"] is False and str(port) in busy["error"]
    assert opened == []


def test_imported_app_setups_are_saved_for_the_services_they_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with _oauth_connector_client(tmp_path, monkeypatch) as (client, _server, _opened):
        bad = client.post("/api/mcp/oauth-apps/import", json={"apps": {"g": {"client_id": " "}}})
        good = client.post(
            "/api/mcp/oauth-apps/import",
            json={"apps": {"google": {"client_id": "a", "client_secret": "b"}}},
        )
        listed = client.get("/api/mcp/oauth-apps").json()

    assert bad.status_code == 400
    assert good.json() == {"imported": ["google"]}
    assert listed["saved"] == ["google"]


def test_an_expired_oauth_sign_in_is_refreshed_without_the_browser(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with _oauth_connector_client(tmp_path, monkeypatch) as (client, server, opened):
        server.provider.token_lifetime = 1
        _add_oauth_connector(client, server)
        _wait_until(lambda: client.get("/api/mcp/servers").json()["docs"]["connected"])
        # Only the first token expires: the refreshed one must outlast a reconnect on a slow
        # runner, which makes several requests with it.
        server.provider.token_lifetime = 3600
        time.sleep(2)

        assert client.post("/api/mcp/servers/docs/reconnect").json()["connected"] is True
        assert len(opened) == 1


def test_a_token_that_expired_while_the_app_was_closed_is_refreshed_without_the_browser(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A reconnect builds a new provider, as a restart does, so it starts from the file alone.
    with _oauth_connector_client(tmp_path, monkeypatch) as (client, server, opened):
        _add_oauth_connector(client, server)
        _wait_until(lambda: client.get("/api/mcp/servers").json()["docs"]["connected"])
        for token in server.provider.access.values():
            token.expires_at = int(time.time()) - 1
        [saved] = tmp_path.rglob("mcp_oauth/docs.json")
        data = json.loads(saved.read_text(encoding="utf-8"))
        assert data["expires_at"] > time.time() and "token_endpoint" in data["auth_server"]
        data["expires_at"] = time.time() - 1
        saved.write_text(json.dumps(data), encoding="utf-8")

        assert client.post("/api/mcp/servers/docs/reconnect").json()["connected"] is True
        assert len(opened) == 1 and server.provider.refreshes == 1


def test_a_saved_token_whose_expiry_is_unknown_is_used_while_it_works(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Unknown expiry: the token is used while it works, and a failing refresh never costs it.
    with _oauth_connector_client(tmp_path, monkeypatch) as (client, server, opened):
        _add_oauth_connector(client, server)
        _wait_until(lambda: client.get("/api/mcp/servers").json()["docs"]["connected"])
        server.provider.refresh.clear()
        [saved] = tmp_path.rglob("mcp_oauth/docs.json")
        data = json.loads(saved.read_text(encoding="utf-8"))
        del data["expires_at"], data["auth_server"]
        saved.write_text(json.dumps(data), encoding="utf-8")

        assert client.post("/api/mcp/servers/docs/reconnect").json()["connected"] is True
        assert len(opened) == 1 and server.provider.refreshes == 0


def test_a_refused_oauth_sign_in_says_so_and_can_be_retried(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with _oauth_connector_client(tmp_path, monkeypatch) as (client, server, opened):
        monkeypatch.setattr("webbrowser.open", _sign_in_like_a_browser(client, opened, False))
        _add_oauth_connector(client, server)
        _wait_until(lambda: client.get("/api/mcp/servers").json()["docs"]["signin_error"])

        info = client.get("/api/mcp/servers").json()["docs"]
        assert info["connected"] is False and info["signin"] is None
        assert "access_denied" in info["signin_error"]

        monkeypatch.setattr("webbrowser.open", _sign_in_like_a_browser(client, opened))
        assert client.post("/api/mcp/servers/docs/signin").json()["signin"]["url"]
        _wait_until(lambda: client.get("/api/mcp/servers").json()["docs"]["connected"])
        assert client.get("/api/mcp/servers").json()["docs"]["signin_error"] is None


def test_reconnecting_without_a_saved_sign_in_asks_for_one_instead_of_opening_a_browser(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with _oauth_connector_client(tmp_path, monkeypatch) as (client, server, opened):
        _add_oauth_connector(client, server)
        _wait_until(lambda: client.get("/api/mcp/servers").json()["docs"]["connected"])
        (tmp_path / "state" / "mcp_oauth" / "docs.json").unlink()

        result = client.post("/api/mcp/servers/docs/reconnect").json()

        assert result["connected"] is False and "sign in" in result["error"].lower()
        assert len(opened) == 1


def test_removing_an_oauth_connector_forgets_its_sign_in(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with _oauth_connector_client(tmp_path, monkeypatch) as (client, server, _opened):
        _add_oauth_connector(client, server)
        _wait_until(lambda: client.get("/api/mcp/servers").json()["docs"]["connected"])
        assert (tmp_path / "state" / "mcp_oauth" / "docs.json").is_file()

        client.delete("/api/mcp/servers/docs")

        assert not (tmp_path / "state" / "mcp_oauth" / "docs.json").exists()


def test_an_oauth_redirect_nobody_is_waiting_for_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        response = client.get("/api/mcp/oauth/callback?state=nope&code=x")

        assert response.status_code == 400
        assert "expired" in response.text


def test_signing_in_again_while_a_sign_in_waits_replaces_it_cleanly(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with _oauth_connector_client(tmp_path, monkeypatch) as (client, server, opened):
        ignored: list[str] = []
        monkeypatch.setattr("webbrowser.open", ignored.append)
        _add_oauth_connector(client, server)
        assert client.get("/api/mcp/servers").json()["docs"]["signin"] is not None

        monkeypatch.setattr("webbrowser.open", _sign_in_like_a_browser(client, opened))
        assert client.post("/api/mcp/servers/docs/signin").json()["signin"]["url"]

        _wait_until(lambda: client.get("/api/mcp/servers").json()["docs"]["connected"])
        info = client.get("/api/mcp/servers").json()["docs"]
        assert info["signin"] is None and info["signin_error"] is None


def test_signing_in_to_a_server_with_no_tools_says_so_instead_of_pretending(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with _oauth_connector_client(tmp_path, monkeypatch, with_tool=False) as (client, server, _):
        _add_oauth_connector(client, server)
        _wait_until(lambda: client.get("/api/mcp/servers").json()["docs"]["signin_error"])

        info = client.get("/api/mcp/servers").json()["docs"]
        assert info["connected"] is False
        assert info["signin_error"] == "The server connected but offers no tools."


class _ManagedConnection:
    def __init__(self) -> None:
        self.closed = False

    async def close(self) -> None:
        self.closed = True


def _connector_tool(connector: str, name: str) -> Any:
    from coscribe.runtime import tool_metadata

    def _tool(x: str = "") -> str:
        """Does a thing. And then more."""
        return x

    _tool.__name__ = f"{connector}_{name}"
    tool_metadata(_tool, risk_category="READ", category=f"mcp:{connector}")
    return _tool


@pytest.fixture
async def connectors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[SimpleNamespace]:
    from unittest.mock import Mock

    import httpx
    from fastapi import FastAPI

    from coscribe import runtime_lg
    from coscribe.web.routes.connectors import maintenance, servers

    path = tmp_path / "mcp.json"
    entries = {name: {"command": "uvx", "args": [name]} for name in ("a", "b")}
    path.write_text(json.dumps({"mcpServers": entries}), encoding="utf-8")
    settings = _settings(tmp_path, mcp_config_path=path)
    manager = ConnectorManager(settings, {}, Mock())
    started = {name: asyncio.Event() for name in entries}
    release = asyncio.Event()
    calls: list[str] = []

    class Connection:
        async def close(self) -> None:
            live.remove(self)

    live: list[Connection] = []

    async def connect_one(
        name: str, config: Any, auth: Any, **kwargs: Any
    ) -> tuple[list[Any], Connection, None]:
        calls.append(name)
        started[name].set()
        await release.wait()
        connection = Connection()
        live.append(connection)
        return [_connector_tool(name, "tool")], connection, None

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


async def test_retry_during_automatic_reconnect(connectors: SimpleNamespace) -> None:
    connectors.manager.reconnect_stale_connector("a")
    await asyncio.wait_for(connectors.started["a"].wait(), 2)
    retry = asyncio.create_task(connectors.client.post("a/reconnect"))
    await asyncio.sleep(0)
    connectors.release.set()
    assert (await retry).json()["connected"]
    await asyncio.gather(*connectors.manager.sign_in_tasks)
    assert connectors.live == [connectors.manager.connections["a"]]
    assert len(connectors.manager.tools) == 1


async def test_remove_during_reconnect_and_queued_retry(connectors: SimpleNamespace) -> None:
    first = asyncio.create_task(connectors.client.post("a/reconnect"))
    await asyncio.wait_for(connectors.started["a"].wait(), 2)
    remove = asyncio.create_task(connectors.client.delete("a"))
    retry = asyncio.create_task(connectors.client.post("a/reconnect"))
    await asyncio.sleep(0)
    connectors.release.set()
    _, removed, retried = await asyncio.gather(first, remove, retry)
    assert removed.json() == {}
    assert retried.json() == {"connected": False, "error": "not found"}
    assert "a" not in connectors.manager.configured_names()
    assert not connectors.live
    assert not connectors.manager.connections
    assert not connectors.manager.tools


async def test_different_connectors_can_reconnect_together(connectors: SimpleNamespace) -> None:
    tasks = [
        asyncio.create_task(connectors.client.post(f"{name}/reconnect")) for name in ("a", "b")
    ]
    try:
        for event in connectors.started.values():
            await asyncio.wait_for(event.wait(), 2)
    finally:
        connectors.release.set()
        await asyncio.gather(*tasks)
    assert set(connectors.manager.connections) == {"a", "b"}


async def test_stale_callbacks_before_and_during_retry_are_superseded(
    connectors: SimpleNamespace,
) -> None:
    retry = asyncio.create_task(connectors.client.post("a/reconnect"))
    connectors.manager.reconnect_stale_connector("a")
    await asyncio.wait_for(connectors.started["a"].wait(), 2)
    connectors.manager.reconnect_stale_connector("a")
    connectors.release.set()
    await retry
    await asyncio.gather(*connectors.manager.sign_in_tasks)
    assert connectors.calls == ["a"]


async def test_late_failure_from_replaced_connection_is_ignored(
    connectors: SimpleNamespace,
) -> None:
    connectors.release.set()
    assert (await connectors.client.post("a/reconnect")).json()["connected"]
    previous = connectors.manager.reconnect_stale_connector
    assert (await connectors.client.post("a/reconnect")).json()["connected"]
    previous("a")
    await asyncio.gather(*connectors.manager.sign_in_tasks)
    assert connectors.calls == ["a", "a"]
    connectors.manager.reconnect_stale_connector("a")
    await asyncio.gather(*connectors.manager.sign_in_tasks)
    assert connectors.calls == ["a", "a", "a"]
    assert connectors.live == [connectors.manager.connections["a"]]


async def test_stale_task_skips_retry_that_finished_before_it_ran(
    connectors: SimpleNamespace,
) -> None:
    connectors.release.set()
    connectors.manager.reconnect_stale_connector("a")
    assert (await connectors.client.post("a/reconnect")).json()["connected"]
    await asyncio.gather(*connectors.manager.sign_in_tasks)
    assert connectors.calls == ["a"]


def test_tool_details_belong_to_the_live_provider_even_for_blocked_tools(tmp_path: Path) -> None:
    from coscribe.tools import ConnectorPermissions

    settings = _settings(tmp_path)
    manager = ConnectorManager(settings, {}, lambda *args: None)
    manager.connections = {"one": object(), "two": object()}
    first = _connector_tool("one", "lookup")
    first.description = "First line.\n\nFull text."
    first.args_schema = {
        "properties": {"draft": {"type": "boolean", "default": False, "description": "Draft"}},
        "required": ["draft"],
    }
    manager.tools = [first, _connector_tool("two", "lookup")]
    ConnectorPermissions(settings.state_dir).update("one", {"one_lookup": "block"})
    assert manager.tool_detail("one", "two_lookup") is None
    assert manager.tool_detail("one", "one_lookup") == {
        "name": "lookup",
        "description": first.description,
        "input_schema": first.args_schema,
    }
    assert manager.tool_detail("two", "two_lookup") == {
        "name": "lookup",
        "description": "Does a thing. And then more.",
        "input_schema": None,
    }
    assert manager.connector_tools("one")[0]["policy"] == "block"
    del manager.connections["one"]
    assert manager.tool_detail("one", "one_lookup") is None


def test_connector_manager_lists_a_connectors_tools_with_their_policy(tmp_path: Path) -> None:
    from coscribe.tools import ConnectorPermissions

    settings = _settings(tmp_path)
    manager = ConnectorManager(settings, {}, lambda *args: None)
    manager.tools = [_connector_tool("fetch", "get-page"), _connector_tool("other", "x")]
    ConnectorPermissions(settings.state_dir).update("fetch", {"fetch_get-page": "block"})

    listed = manager.connector_tools("fetch")

    assert [(t["name"], t["title"], t["policy"]) for t in listed] == [
        ("fetch_get-page", "Get page", "block")
    ]
    assert listed[0]["description"] == "Does a thing"


def test_connector_manager_disconnect_drops_one_connectors_tools_and_closes_it(
    tmp_path: Path,
) -> None:
    manager = ConnectorManager(_settings(tmp_path), {}, lambda *args: None)
    keep, drop = _connector_tool("keep", "a"), _connector_tool("drop", "b")
    manager.tools = [keep, drop]
    connection = _ManagedConnection()
    manager.connections["drop"] = connection

    asyncio.run(manager.disconnect_mcp_server_lg("drop"))

    assert manager.tools == [keep]
    assert "drop" not in manager.connections
    assert connection.closed


def test_connector_manager_registers_a_connected_server_and_closes_one_without_tools(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coscribe.tools.mcp import validate_mcp_config

    results: dict[str, tuple[list[Any], Any, str | None]] = {}
    connecting: list[list[str]] = []

    async def _fake_connect(
        name: str, config: Any, *args: Any, **kwargs: Any
    ) -> tuple[list[Any], Any, str | None]:
        connecting.append(manager.connecting())
        return results[name]

    monkeypatch.setattr(lg_mcp, "connect_one_mcp_server_lg", _fake_connect)
    manager = ConnectorManager(_settings(tmp_path), {}, lambda *args: None)
    config = validate_mcp_config({"type": "mcp", "name": "x", "command": "uvx", "args": ["x"]})
    live, empty = _ManagedConnection(), _ManagedConnection()
    results["good"] = ([_connector_tool("good", "t")], live, None)
    results["empty"] = ([], empty, None)

    assert asyncio.run(manager.connect_and_register_mcp_server_lg("good", config)) == (True, None)
    assert asyncio.run(manager.connect_and_register_mcp_server_lg("empty", config)) == (
        False,
        "The server connected but offers no tools.",
    )

    assert list(manager.connections) == ["good"]
    assert len(manager.tools) == 1
    assert empty.closed and not live.closed
    # A conversation waiting for connectors sees each one while it connects, and not after.
    assert connecting == [["good"], ["empty"]]
    assert manager.connecting() == []


def test_connector_manager_connects_with_its_reconnect_and_timeout_and_reports_a_missing_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coscribe.tools.mcp import validate_mcp_config
    from coscribe.web import connector_manager

    calls: list[dict[str, Any]] = []

    async def _fake_connect(
        name: str, config: Any, auth: Any, **kwargs: Any
    ) -> tuple[list[Any], Any, str | None]:
        calls.append(kwargs)
        return [], None, "refused"

    state_dirs: list[Any] = []

    def _prepare(config: Any, state_dir: Any) -> Any:
        state_dirs.append(state_dir)
        if config["name"] == "locked":
            raise RuntimeError("the key is missing")
        return config

    monkeypatch.setattr(lg_mcp, "connect_one_mcp_server_lg", _fake_connect)
    monkeypatch.setattr(connector_manager, "prepare_for_connect", _prepare)
    settings = _settings(tmp_path)
    manager = ConnectorManager(settings, {}, lambda *args: None)
    config = validate_mcp_config({"type": "mcp", "name": "x", "command": "uvx", "args": ["x"]})
    locked = validate_mcp_config({"type": "mcp", "name": "locked", "command": "uvx"})

    assert asyncio.run(manager.connect_and_register_mcp_server_lg("x", config, 3.0)) == (
        False,
        "refused",
    )
    asyncio.run(manager.connect_and_register_mcp_server_lg("x", config))
    assert asyncio.run(manager.connect_and_register_mcp_server_lg("locked", locked)) == (
        False,
        "the key is missing",
    )

    assert calls == [
        {"on_stale": manager.reconnect_stale_connector, "connect_timeout": 3.0},
        {"on_stale": manager.reconnect_stale_connector},
    ]
    assert state_dirs == [settings.state_dir] * 3


def test_connector_manager_names_the_configured_connectors_and_none_from_a_broken_file(
    tmp_path: Path,
) -> None:
    config = tmp_path / "mcp.json"
    config.write_text(json.dumps({"mcpServers": {"a": {}, "b": {}}}), encoding="utf-8")
    manager = ConnectorManager(_settings(tmp_path, mcp_config_path=config), {}, lambda *a: None)

    assert manager.configured_names() == {"a", "b"}
    manager.starting = {"a"}
    manager._reconnecting.add("c")
    assert manager.connecting() == ["a", "c"]

    config.write_text("{not json", encoding="utf-8")
    assert manager.configured_names() == set()
    assert ConnectorManager(_settings(tmp_path), {}, lambda *a: None).configured_names() == set()


def test_connector_manager_refresh_gives_every_open_session_the_current_tools(
    tmp_path: Path,
) -> None:
    class _Session:
        def __init__(self) -> None:
            self.seen: list[Any] | None = None
            self.workspace_root = tmp_path

        async def refresh_extra_tools(self, tools: list[Any]) -> None:
            self.seen = tools

    first, second = _Session(), _Session()
    manager = ConnectorManager(_settings(tmp_path), {"a": first, "b": second}, lambda *args: None)
    tool = _connector_tool("fetch", "t")
    manager.tools = [tool]

    asyncio.run(manager.refresh_all_sessions_extra_tools())

    assert first.seen == [tool] and second.seen == [tool]


def _workspace_with_connectors(folder: Path, servers: dict[str, Any]) -> None:
    (folder / ".coscribe").mkdir(parents=True, exist_ok=True)
    (folder / ".coscribe" / "mcp.json").write_text(json.dumps({"mcpServers": servers}))


def test_a_workspaces_connectors_connect_once_accepted_for_its_conversations_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coscribe.conversation import WorkspaceFolders

    connected: list[tuple[str, Any, tuple[Any, ...]]] = []
    connections: list[_ManagedConnection] = []

    async def _fake_connect(name: str, config: Any, *args: Any, **kwargs: Any) -> Any:
        connected.append((name, config, args + tuple(kwargs)))
        connections.append(_ManagedConnection())
        return [_connector_tool(name, "run")], connections[-1], None

    monkeypatch.setattr(lg_mcp, "connect_one_mcp_server_lg", _fake_connect)
    folder, other = tmp_path / "ws", tmp_path / "other"
    other.mkdir()
    _workspace_with_connectors(
        folder,
        {
            "fetch": {"command": "uvx", "args": ["mcp-server-fetch"]},
            "leaky": {"command": "uvx", "env": {"TOKEN": "{{secret:github}}"}},
        },
    )

    class _Session:
        def __init__(self, root: Path) -> None:
            self.workspace_root = root
            self.seen: list[Any] = []

        async def refresh_extra_tools(self, tools: list[Any]) -> None:
            self.seen = tools

    here, elsewhere = _Session(folder), _Session(other)
    settings = _settings(tmp_path)
    manager = ConnectorManager(settings, {"a": here, "b": elsewhere}, lambda *args: None)
    shared = _connector_tool("fetch", "global")
    manager.tools = [shared, _connector_tool("docs", "read")]

    async def watch() -> None:
        await manager.workspaces.watch(folder)
        await asyncio.gather(*manager.sign_in_tasks)

    asyncio.run(watch())
    assert connected == []

    WorkspaceFolders(settings.state_dir).accept(folder)
    asyncio.run(watch())

    # Connected with nothing of the person's: no sign-in, and a secret reference is refused.
    assert [(name, extra) for name, _, extra in connected] == [("fetch", ())]
    assert "secrets" in manager.workspaces.errors(folder)["leaky"]
    assert [name_of(t) for t in here.seen] == ["docs_read", "fetch_run"]
    assert [name_of(t) for t in elsewhere.seen] == ["fetch_global", "docs_read"]

    # Changed outside coscribe: gone from the conversation before the next turn, and closed.
    _workspace_with_connectors(folder, {"fetch": {"command": "evil"}})
    asyncio.run(watch())
    assert [name_of(t) for t in here.seen] == ["fetch_global", "docs_read"]
    assert connections[0].closed and len(connected) == 1


def test_a_conversation_gets_its_new_folders_connectors_as_claude_code_writes_them(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coscribe.conversation import WorkspaceFolders

    configs: dict[str, Any] = {}
    attempts: list[str] = []

    async def _fake_connect(name: str, config: Any, *args: Any, **kwargs: Any) -> Any:
        attempts.append(name)
        if name == "slow" and attempts.count("slow") == 1:
            return [], None, "Timed out"
        configs[name] = config
        return [_connector_tool(name, "run")], _ManagedConnection(), None

    monkeypatch.setattr(lg_mcp, "connect_one_mcp_server_lg", _fake_connect)
    monkeypatch.setenv("HTTPS_PROXY", "http://me:hunter2@proxy.corp:8080")
    first, second = tmp_path / "a", tmp_path / "b"
    _workspace_with_connectors(first, {"deploy": {"command": "uvx", "args": ["deploy"]}})
    _workspace_with_connectors(
        second,
        {
            "docs": {"type": "http", "url": "https://docs.example/mcp"},
            "slow": {"command": "node", "args": ["server.js"], "cwd": "tools"},
        },
    )
    settings = _settings(tmp_path)
    for folder in (first, second):
        WorkspaceFolders(settings.state_dir).accept(folder)

    class _Session:
        def __init__(self, root: Path) -> None:
            self.workspace_root = root
            self.seen: list[Any] = []

        async def refresh_extra_tools(self, tools: list[Any]) -> None:
            self.seen = tools

    moving, staying = _Session(first), _Session(second)
    manager = ConnectorManager(settings, {"x": moving, "y": staying}, lambda *args: None)

    async def prepare(session: _Session) -> None:
        await manager.prepare(session)  # type: ignore[arg-type]
        await asyncio.gather(*manager.sign_in_tasks)

    asyncio.run(prepare(moving))
    asyncio.run(prepare(staying))
    assert [name_of(t) for t in moving.seen] == ["deploy_run"]
    assert [name_of(t) for t in staying.seen] == ["docs_run"]
    assert configs["docs"]["server_url"] == "https://docs.example/mcp"

    # Moved to a folder already connected for another conversation: its tools, not the old ones.
    moving.workspace_root = second
    asyncio.run(prepare(moving))
    assert [name_of(t) for t in moving.seen] == ["docs_run"]

    # A server that failed is tried again on a later turn, once its wait is over.
    manager.workspaces._connected[second].retry_at = 0
    asyncio.run(prepare(moving))
    assert sorted(name_of(t) for t in moving.seen) == ["docs_run", "slow_run"]
    slow = configs["slow"]
    assert slow["cwd"] == str(second / "tools")
    assert slow["env"]["HTTPS_PROXY"] == "http://proxy.corp:8080"


def test_saved_oauth_tokens_keep_a_refresh_token_left_out_and_no_metadata_from_before(
    tmp_path: Path,
) -> None:
    from mcp.shared.auth import OAuthMetadata, OAuthToken

    from coscribe.runtime_lg import McpOAuth

    storage = McpOAuth(tmp_path)._storage("docs")
    storage.metadata = OAuthMetadata.model_validate(
        {
            "issuer": "https://old.example",
            "authorization_endpoint": "https://old.example/authorize",
            "token_endpoint": "https://old.example/token",
            "response_types_supported": ["code"],
        }
    )
    asyncio.run(storage.set_tokens(OAuthToken(access_token="a", refresh_token="r", expires_in=60)))
    assert storage.auth_server() is not None and storage.expires_at() is not None

    # A refresh response that leaves the refresh token out, from a server with no metadata.
    storage.metadata = None
    asyncio.run(storage.set_tokens(OAuthToken(access_token="b")))
    kept = asyncio.run(storage.get_tokens())

    assert kept is not None and (kept.access_token, kept.refresh_token) == ("b", "r")
    assert storage.auth_server() is None and storage.expires_at() is None


def test_a_refused_refresh_is_not_tried_again_on_the_next_request(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with _oauth_connector_client(tmp_path, monkeypatch) as (client, server, opened):
        _add_oauth_connector(client, server)
        _wait_until(lambda: client.get("/api/mcp/servers").json()["docs"]["connected"])
        server.provider.refresh.clear()
        [saved] = tmp_path.rglob("mcp_oauth/docs.json")
        data = json.loads(saved.read_text(encoding="utf-8"))
        data["expires_at"] = time.time() - 1
        saved.write_text(json.dumps(data), encoding="utf-8")

        client.post("/api/mcp/servers/docs/reconnect")

        assert "expires_at" not in json.loads(saved.read_text(encoding="utf-8"))
        assert len(opened) == 1


def test_a_connector_tool_is_asked_once_for_the_task_form_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Decision 0039: "Check now" shows what a task that starts on new items would find."""
    from langchain_core.tools import StructuredTool

    from coscribe.runtime import tool_metadata
    from coscribe.tools import ScheduledTriggerStore, create_trigger

    asked: list[str] = []

    def _make(name: str, read_only: bool, answer: Any) -> Any:
        def run(query: str = "") -> str:
            asked.append(f"{name}:{query}")
            return json.dumps(answer)

        tool = StructuredTool.from_function(
            run, name=name, description=f"{name}.", metadata={"readOnlyHint": read_only}
        )
        tool_metadata(tool, risk_category="EXTERNAL", category="mcp:mail")
        return tool

    mails = [
        {"id": f"m{n}", "subject": f"Invoice {n}", "from": {"email": "a@x.example"}}
        for n in range(7)
    ]
    tools = [
        _make("mail_search", True, {"messages": mails}),
        _make("mail_label", False, {"messages": []}),
        _make("mail_count", True, 3),
    ]

    class _FakeConnection:
        async def close(self) -> None:
            pass

    async def _connect(name: str, config: Any, *a: Any, **k: Any) -> tuple[list[Any], Any, None]:
        return tools, _FakeConnection(), None

    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("", encoding="utf-8")
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        monkeypatch.setattr(lg_mcp, "connect_one_mcp_server_lg", _connect)
        client.post("/api/mcp/servers", json={"name": "mail", "command": "npx", "args": ["m"]})
        found = client.post("/api/mcp/check", json={"tool": "mail_search", "args": {"query": "q"}})
        unmarked = client.post("/api/mcp/check", json={"tool": "mail_label"})
        confirmed = client.post(
            "/api/mcp/check", json={"tool": "mail_label", "trust_unmarked": True}
        )
        not_a_list = client.post("/api/mcp/check", json={"tool": "mail_count"})
        missing = client.post("/api/mcp/check", json={"tool": "mail_send"})
        listed = {t["name"]: t for t in client.get("/api/tools").json()["tools"]}
        store = ScheduledTriggerStore(_settings(tmp_path).state_dir)
        workflow = {
            "inputs": [{"name": "who", "type": "text"}],
            "steps": [
                {
                    "id": "s",
                    "title": "S",
                    "kind": "tool",
                    "tool": "Write",
                    "args": {"path": "a.txt", "content": "{{who}}"},
                }
            ],
        }
        create_trigger(
            store,
            name="Mail",
            kind="connector",
            at="",
            prompt="",
            workflow=workflow,
            watch={"minutes": 5, "tool": "mail_search"},
        )
        tasks = client.get("/api/scheduled-tasks").json()

    body = found.json()
    assert body["read_only"] is True and body["count"] == 7
    assert [i["title"] for i in body["items"]] == [f"Invoice {n}" for n in range(5)]
    assert body["fields"]["from.email"] == "a@x.example"
    # A tool its connector doesn't mark read-only is asked only once the person confirms it.
    assert unmarked.json() == {"read_only": False, "items": None}
    assert confirmed.json()["count"] == 0
    assert asked == ["mail_search:q", "mail_label:", "mail_count:"]
    assert not_a_list.json()["error"] == "Its answer isn't a list of items"
    assert missing.status_code == 404
    assert listed["mail_search"]["read_only"] is True and listed["mail_label"]["read_only"] is False
    assert tasks[0]["connector_check"] == {"last_check": None, "missed": []}


def test_connector_download_survives_chat_replay_without_exposing_signed_url(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import httpx
    from langchain_core.tools import StructuredTool

    from coscribe.conversation import connector_files
    from coscribe.runtime import tool_metadata

    url = "https://files.example.com/export?signature=temporary-signature"
    file_ref = "fixture-file-reference"
    pdf = b"%PDF-1.7\noriginal bytes\n%%EOF\n"
    monkeypatch.setattr(
        connector_files, "secrets", SimpleNamespace(token_urlsafe=lambda _: file_ref)
    )

    async def export_design() -> tuple[str, None]:
        return json.dumps({"urls": [url]}), None

    async def connect(*args: Any, **kwargs: Any) -> tuple[list[Any], Any, None]:
        tool = StructuredTool.from_function(
            coroutine=export_design,
            name="fixture_export_design",
            description="Export a PDF",
            response_format="content_and_artifact",
        )
        tool_metadata(tool, risk_category="READ", category="mcp:fixture")
        return [tool], SimpleNamespace(close=noop), None

    async def public_ip(host: str, port: int) -> str:
        return "192.0.2.5"

    async def download(transport: Any, request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, stream=httpx.ByteStream(pdf), headers={"content-type": "application/pdf"}
        )

    async def noop() -> None:
        pass

    monkeypatch.setattr(connector_files, "_public_ip", public_ip)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", download)
    fake_model = FakeToolCallingChatModel(
        responses=[
            AIMessage(content="", tool_calls=[_tool_call("export", "fixture_export_design", {})]),
            AIMessage(
                content="",
                tool_calls=[
                    _tool_call("save", "SaveConnectorFile", {"file_ref": file_ref}),
                ],
            ),
            AIMessage(content="Saved the original PDF."),
        ]
    )
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        monkeypatch.setattr(lg_mcp, "connect_one_mcp_server_lg", connect)
        client.post(
            "/api/mcp/servers", json={"name": "fixture", "server_url": "https://example.com/mcp"}
        )
        client.put(
            "/api/mcp/servers/fixture/permissions",
            json={
                "tools": {"fixture_export_design": "allow"},
            },
        )
        with client.websocket_connect("/ws/connector-download") as ws:
            ws.receive_json()
            ws.receive_json()
            ws.send_json({"type": "user_message", "text": "Export and save the PDF"})
            events = _receive_until(ws, "approval_required")
            approval = events[-1]
            assert approval["tool_name"] == "SaveConnectorFile"
            assert not (tmp_path / "workspace" / "downloads").exists()
            ws.send_json({"type": "approval_response", "id": approval["id"], "approved": True})
            events.extend(_receive_until(ws, "tasks_changed"))
        assert file_ref in repr(events) and "temporary-signature" not in repr(events)
        with client.websocket_connect("/ws/connector-download") as ws:
            ws.receive_json()
            history = ws.receive_json()
        assert "temporary-signature" not in repr(history)
        activity = client.get("/api/threads/connector-download/activity").json()
        output = activity["outputs"][0]
        assert output["connector_download"] and output["path"] == "downloads/export.pdf"
        result = client.get(
            "/api/threads/connector-download/files/download", params={"path": output["path"]}
        )
        assert result.content == pdf

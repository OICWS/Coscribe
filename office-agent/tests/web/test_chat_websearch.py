"""Real chat selection and Settings, with scripted models and in-memory HTTP responses."""

import contextlib
import copy
import json
import threading
from contextvars import copy_context
from types import SimpleNamespace
from unittest.mock import patch

import httpx
import pytest
from langchain_core.messages import AIMessage

from coscribe import coordinator
from coscribe.conversation.thread_meta import SearchAccount
from coscribe.runtime_lg import providers
from coscribe.tools.web import websearch

from .helpers import (
    FakeToolCallingChatModel,
    _client_lg,
    _tool_call,
    _turn_event,
    conversation_session,
    web_app,
)

QUERY = "Moon site:example.org"
FREE = [{"href": "https://free.example/", "body": "public", "title": "fallback"}]
ORIGINAL = web_app.ChatSessionLG
KEY = "COSCRIBE_PAID_WEB_SEARCH_ENABLED"


def script(hold):
    class Chat(FakeToolCallingChatModel):
        def _stream(self, *args, **kwargs):
            # A model switch can replace the responder after the tool call. Each
            # user turn gets exactly one request even when the model is new.
            messages = args[0] if args else kwargs["messages"]
            response = messages[-1].type == "tool"
            self.i = 2 * (self.i // 2) + int(response)
            if hold.pause and not response:
                hold.entered.set()
                assert hold.release.wait(8)
            yield from super()._stream(*args, **kwargs)

    return Chat(
        responses=[
            message
            for seq in range(12)
            for message in (
                AIMessage(
                    content="",
                    tool_calls=[_tool_call(f"call-{seq}", "WebSearch", {"query": QUERY})],
                ),
                AIMessage(content="done"),
            )
        ]
    )


@pytest.fixture
def rig(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv(KEY, raising=False)
    monkeypatch.setenv("COSCRIBE_ALLOWED_HOSTS", "testserver")
    monkeypatch.setenv("COSCRIBE_DEFAULT_PERMISSION_MODE", "manual")
    monkeypatch.setenv("COSCRIBE_APP_DATA_DIR", str(tmp_path / "app"))
    r = SimpleNamespace(
        pause=False,
        release=threading.Event(),
        entered=threading.Event(),
        requests=[],
        built=[],
        sessions=[],
        fail=False,
        connections={
            "a": {"base_url": "https://api.deepseek.com/v1", "api_key": "synthetic-A"},
            "b": {"base_url": "https://api.z.ai/api/paas/v4", "api_key": "synthetic-B"},
            "c": {"base_url": "https://api.deepseek.com", "api_key": "synthetic-C"},
            "d": {"base_url": "https://unsupported.example/v1", "api_key": "synthetic-D"},
        },
    )

    def session(**kwargs):
        s = ORIGINAL(**kwargs)
        r.sessions.append(s)
        return s

    def build(name, config):
        if name == "fail":
            raise ValueError("synthetic construction failure")
        model = script(r)
        r.built.append((model, config["api_key"]))
        return model

    def serve(req):
        user = req.headers["authorization"].removeprefix("Bearer ")
        r.requests.append(user)
        if user == "synthetic-B":
            assert str(req.url) == "https://api.z.ai/api/paas/v4/web_search"
            assert json.loads(req.content) == {
                "search_query": QUERY,
                "count": 5,
                "search_engine": "search-prime",
            }
            data = {"search_result": [{"title": "ok", "link": "https://result.example/"}]}
        else:
            assert str(req.url) == "https://api.deepseek.com/v1/tools/search"
            assert json.loads(req.content) == {"query": QUERY, "count": 5}
            data = {"results": [{"title": "ok", "url": "https://result.example/"}]}
        if r.fail:
            return httpx.Response(429, json={})
        return httpx.Response(200, json=data)

    def free(query, count):
        assert (query, count) == (QUERY, 5)
        r.requests.append("free")
        return FREE

    def no_account(*args, **kwargs):
        pytest.fail("real credential path or legacy provider list reached")

    # No provider files, credentials or SDK account. Exercise the actual provider selector.
    monkeypatch.setattr(web_app, "ChatSessionLG", session)
    monkeypatch.setattr(web_app, "load_custom_providers", lambda _: copy.deepcopy(r.connections))
    monkeypatch.setattr(
        conversation_session, "load_custom_providers", lambda _: copy.deepcopy(r.connections)
    )
    monkeypatch.setattr(web_app, "_configured_models", lambda _: [n + ":x" for n in r.connections])
    monkeypatch.setattr(providers, "_custom_chat_model", build)
    monkeypatch.setattr(coordinator, "load_custom_providers", no_account)
    monkeypatch.setattr(websearch, "_free_search", free)
    mock = httpx.MockTransport(serve)
    monkeypatch.setattr(
        httpx.HTTPTransport, "handle_request", lambda _, req: mock.handle_request(req)
    )

    @contextlib.contextmanager
    def app():
        with _client_lg(
            tmp_path,
            monkeypatch,
            script(r),
            default_model="a:x",
            providers_config_path=tmp_path / "absent.json",
        ) as client:
            monkeypatch.setattr(
                conversation_session, "resolve_chat_model", providers.resolve_chat_model
            )
            yield client

    r.app = app
    return r


def start(ws, expected):
    assert ws.receive_json()["model"] == expected
    assert ws.receive_json()["type"] == "history"


def switch(ws, choice):
    ws.send_json({"type": "switch_model", "model": choice})
    while True:
        reply = _turn_event(ws)
        if reply["type"] == "state" and reply["model"] == choice:
            return


def send(ws):
    ws.send_json({"type": "user_message", "text": "synthetic user turn"})


def finish(ws):
    while True:
        msg = _turn_event(ws)
        assert msg["type"] != "approval_required"
        if msg["type"] == "tasks_changed":
            return


def search(r, ws, *expected):
    before = len(r.requests)
    send(ws)
    finish(ws)
    actual = r.requests[before:]
    assert actual == list(expected)
    if actual and actual[0] != "free":
        assert any(obj is r.sessions[-1].model and marker == actual[0] for obj, marker in r.built)


def test_registered_chat_selection_and_off(rig):
    r = rig
    with r.app() as client, client.websocket_connect("/ws/t_select") as ws:
        start(ws, "a:x")
        search(r, ws, "synthetic-A")
        switch(ws, "b:x")
        search(r, ws, "synthetic-B")
        switch(ws, "d:x")
        search(r, ws, "free")
        r.connections["a"]["header:Authorization"] = "synthetic-override"
        switch(ws, "a:x")
        search(r, ws, "free")
        r.connections["a"] = {"base_url": "https://api.deepseek.com/v1", "api_key": " "}
        switch(ws, "a:x")
        search(r, ws, "free")
        switch(ws, "c:x")
        search(r, ws, "synthetic-C")
        assert client.get("/api/config").json()[KEY] == "true"
        reply = client.post("/api/config", json={"updates": {KEY: "false"}})
        assert reply.json() == {"rejected": {}, "restart_required": False}
        assert client.get("/api/config").json()[KEY] == "false"
        with patch.object(
            websearch, "current_provider_search", side_effect=AssertionError("off lookup")
        ) as current:
            search(r, ws, "free")
            current.assert_not_called()
        client.post("/api/config", json={"updates": {KEY: "true"}})
        assert client.get("/api/config").json()[KEY] == "true"
        r.fail = True
        search(r, ws, "synthetic-C", "free")
        r.fail = False
        search(r, ws, "synthetic-C")
        probe = coordinator.build_coordinator_agent(r.sessions[0].settings, "__tools_probe__")
        tool = next(t for t in probe.tools if t.__name__ == "WebSearch")
        assert tool(QUERY)[0]["url"] == "https://free.example/"
        assert r.requests[-1] == "free"


def test_saved_selection_not_default(rig):
    r = rig
    with r.app() as client, client.websocket_connect("/ws/t_saved") as ws:
        start(ws, "a:x")
        switch(ws, "b:x")
    with r.app() as client, client.websocket_connect("/ws/t_saved") as ws:
        start(ws, "b:x")
        search(r, ws, "synthetic-B")
    del r.connections["b"]
    with r.app() as client, client.websocket_connect("/ws/t_saved") as ws:
        start(ws, "a:x")
        search(r, ws, "synthetic-A")
    assert r.requests == ["synthetic-B", "synthetic-A"]


@pytest.mark.parametrize("fault", ["construct", "send", "persist"])
def test_failed_switch_never_takes_replaced_alias(rig, fault):
    r = rig
    with r.app() as client, client.websocket_connect("/ws/t_rollback") as ws:
        start(ws, "a:x")
        s = r.sessions[0]
        previous = s.model
        r.connections["a"]["api_key"] = "synthetic-replaced"
        search(r, ws, "synthetic-A")
        with contextlib.ExitStack() as resources:
            if fault == "send":
                resources.enter_context(
                    patch.object(s, "send_state", side_effect=RuntimeError("synthetic"))
                )
            if fault == "persist":
                resources.enter_context(
                    patch.object(
                        conversation_session.ThreadModelStore,
                        "set",
                        side_effect=RuntimeError("synthetic"),
                    )
                )
            ws.send_json(
                {"type": "switch_model", "model": "a:fail" if fault == "construct" else "a:x"}
            )
            if fault == "persist":
                assert ws.receive_json()["type"] == "state"
            assert ws.receive_json()["type"] == "error"
        assert s.model is previous and s.model_string == "a:x"
        search(r, ws, "free")
        switch(ws, "a:x")
        search(r, ws, "synthetic-replaced")


def test_mid_turn_switch_keeps_the_old_graph_off_the_new_account(rig):
    r = rig
    with r.app() as client, client.websocket_connect("/ws/t_held") as ws:
        start(ws, "a:x")
        r.pause = True
        send(ws)
        try:
            assert r.entered.wait(6)
            switch(ws, "b:x")
        finally:
            r.pause = False
            r.release.set()
        finish(ws)
        assert r.requests == ["free"]
        search(r, ws, "synthetic-B")


def test_two_open_threads_keep_their_own_accounts(rig):
    r = rig
    with r.app() as client, client.websocket_connect("/ws/t_one") as first:
        start(first, "a:x")
        with client.websocket_connect("/ws/t_two") as second:
            start(second, "a:x")
            switch(second, "c:x")
            search(r, second, "synthetic-C")
            send(first)
            finish(first)
            assert r.requests == ["synthetic-C", "synthetic-A"]
            switch(first, "d:x")
            send(first)
            finish(first)
            assert r.requests[-1] == "free"
            search(r, second, "synthetic-C")
            assert r.requests == ["synthetic-C", "synthetic-A", "free", "synthetic-C"]
            client.post("/api/config", json={"updates": {KEY: "false"}})
            search(r, second, "free")


def test_a_saved_worker_cannot_reuse_another_turn_or_model():
    selected = SearchAccount()
    model = object()
    selected.built(model, "p:x", {"p": {"api_key": "synthetic-only"}})
    selected.confirm(model)
    selected.turn(True)
    saved = copy_context()
    assert selected.current(model, "p:x")
    assert selected.current(object(), "p:x") is None
    assert selected.current(model, "p:y") is None
    selected.turn(False)
    selected.turn(True)
    assert saved.run(selected.current, model, "p:x") is None
    assert selected.current(model, "p:x")
    selected.turn(False)


@pytest.mark.asyncio
async def test_a_turn_started_while_switching_cannot_charge_the_new_model():
    selected = SearchAccount()
    new = object()
    async with selected.switching():
        selected.built(new, "p:x", {"p": {"api_key": "synthetic-only"}})
        selected.turn(True)
        assert selected.current(new, "p:x") is None
        selected.confirm(new)
    assert selected.current(new, "p:x") is None
    selected.turn(False)
    selected.turn(True)
    assert selected.current(new, "p:x")
    selected.turn(False)

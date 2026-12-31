# ruff: noqa: E402
"""Web tests: the internal routes, wake polling and appearance settings."""

import asyncio
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("langgraph", reason="needs the langgraph_spike extra installed")

from dotenv import dotenv_values
from langchain_core.messages import AIMessage, ToolMessage

from coscribe.web.routes import threads as threads_routes

from ..test_web_routes import _flatten
from .helpers import (
    FakeToolCallingChatModel,
    _client_lg,
    _receive_until,
    _settings,
    _tool_call,
)


def test_background_event_bus_fans_out_to_every_subscriber() -> None:
    """Unit-level coverage of background_events.BackgroundEventBus itself,
    independent of FastAPI/asyncio-loop plumbing: two subscribers each get
    their own copy of a published event, and an unsubscribed queue gets
    nothing further."""

    from coscribe.web.background_events import BackgroundEvent, BackgroundEventBus

    async def _run() -> None:
        bus = BackgroundEventBus()
        q1 = bus.subscribe()
        q2 = bus.subscribe()
        bus.publish(
            BackgroundEvent(kind="wake", status="completed", title="research done", thread_id="t1")
        )
        e1 = q1.get_nowait()
        e2 = q2.get_nowait()
        assert (
            e1
            == e2
            == {
                "type": "background_run_completed",
                "kind": "wake",
                "status": "completed",
                "title": "research done",
                "thread_id": "t1",
                "body": "",
            }
        )
        bus.unsubscribe(q1)
        bus.publish(
            BackgroundEvent(kind="wake", status="completed", title="ignored", thread_id="t1")
        )
        assert q1.empty()
        assert q2.get_nowait()["title"] == "ignored"

    asyncio.run(_run())


def test_internal_events_endpoint_is_a_registered_sse_stream(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Structural check that /internal/events exists, is GET-only, and
    responds with a text/event-stream StreamingResponse -- the part of
    background_events_stream (web/app.py) that a real HTTP request never
    finishes exercising in this test suite (see the previous test's
    docstring), covered here without actually driving the infinite
    stream: call the route's endpoint function directly and inspect the
    response object, then explicitly close its body iterator so the
    subscription it opened doesn't linger."""
    fake_model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        route = next(
            r for r in _flatten(client.app.routes) if getattr(r, "path", None) == "/internal/events"
        )
        assert route.methods == {"GET"}

        async def _probe() -> None:
            response = await route.endpoint()
            assert response.media_type == "text/event-stream"
            await response.body_iterator.aclose()

        client.portal.call(_probe)


def test_a_json_body_without_a_json_content_type_is_refused_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A cross-site page can POST to 127.0.0.1 without a CORS preflight
    only if it sends no JSON Content-Type -- such a body must not be
    parsed, or any website could drive these endpoints."""
    opened: list[Any] = []
    monkeypatch.setattr(threads_routes, "open_in_os", lambda path, *, reveal: opened.append(path))
    (tmp_path / "workspace").mkdir()
    (tmp_path / "workspace" / "report.xlsx").write_bytes(b"x")
    fake_model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        request = client.build_request(
            "POST", "/api/threads/t_csrf/files/open", content=b'{"path": "report.xlsx"}'
        )
        assert "content-type" not in request.headers
        response = client.send(request)

    assert response.status_code == 422
    assert opened == []


def test_browser_host_endpoints_refuse_anyone_without_the_desktop_token(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_model = FakeToolCallingChatModel(responses=[])
    reply = {"id": "1", "ok": True, "result": {}}
    with _client_lg(tmp_path, monkeypatch, fake_model, browser_host_token="s3cret") as client:
        assert client.get("/internal/browser-host").status_code == 403
        wrong = {"x-coscribe-browser-token": "guess"}
        assert client.get("/internal/browser-host", headers=wrong).status_code == 403
        assert client.post("/internal/browser-host/result", json=reply).status_code == 403
        right = {"x-coscribe-browser-token": "s3cret"}
        response = client.post("/internal/browser-host/result", json=reply, headers=right)
        assert response.status_code == 200


def test_browser_host_is_closed_when_not_started_by_the_desktop_app(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        headers = {"x-coscribe-browser-token": ""}
        assert client.get("/internal/browser-host", headers=headers).status_code == 403


@pytest.mark.parametrize(
    ("font", "stored"),
    [
        ("inter", "inter"),
        ("default", "default"),
        ("system", "system"),
        ("segoe-ui", "system"),
        ("dyslexic", "default"),
        ("simplified-chinese", "default"),
    ],
)
def test_appearance_settings_save_to_env_and_come_back_without_a_restart(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, font: str, stored: str
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("", encoding="utf-8")
    fake_model = FakeToolCallingChatModel(responses=[])
    updates = {
        "COSCRIBE_THEME": "dark",
        "COSCRIBE_INTERFACE_FONT": font,
        "COSCRIBE_MOTION": "reduced",
        "COSCRIBE_CONVERSATION_VIEW": "simple",
    }
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        body = client.post("/api/config", json={"updates": updates}).json()
        config = client.get("/api/config").json()

    assert body == {"restart_required": False, "rejected": {}}
    expected = {**updates, "COSCRIBE_INTERFACE_FONT": stored}
    assert {key: config[key] for key in updates} == expected
    assert {key: dotenv_values(tmp_path / ".env")[key] for key in updates} == expected


def test_panel_layout_switches_live_and_rejects_unknown_layouts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    env = tmp_path / ".env"
    env.write_text("", encoding="utf-8")
    key = "COSCRIBE_PANEL_LAYOUT"
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        # No saved preference: the frontend supplies Flexible without writing it back.
        assert client.get("/api/config").json()[key] is None
        assert key not in dotenv_values(env)
        for layout in ("tabbed", "flexible"):
            response = client.post("/api/config", json={"updates": {key: layout}})
            assert response.json() == {"restart_required": False, "rejected": {}}
            assert client.get("/api/config").json()[key] == layout
            assert dotenv_values(env)[key] == layout

        invalid = client.post("/api/config", json={"updates": {key: "unknown"}})
        assert key in invalid.json()["rejected"]
        assert client.get("/api/config").json()[key] == "flexible"
        assert dotenv_values(env)[key] == "flexible"


@pytest.mark.parametrize(
    ("stored", "shown"),
    [
        ("segoe-ui", "system"),
        ("dyslexic", "default"),
        ("simplified-chinese", "default"),
        ("unknown", "unknown"),
    ],
)
def test_appearance_reads_legacy_fonts_without_rewriting_settings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, stored: str, shown: str
) -> None:
    monkeypatch.chdir(tmp_path)
    env = tmp_path / ".env"
    env.write_text(f"COSCRIBE_INTERFACE_FONT={stored}\nCOSCRIBE_THEME=dark\n", encoding="utf-8")
    before = env.read_bytes()
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        config = client.get("/api/config").json()
        assert config["COSCRIBE_INTERFACE_FONT"] == shown
        assert config["COSCRIBE_THEME"] == "dark"
    assert env.read_bytes() == before


def test_appearance_settings_refuse_values_the_app_does_not_know(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("", encoding="utf-8")
    fake_model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        body = client.post(
            "/api/config",
            json={"updates": {"COSCRIBE_THEME": "purple", "COSCRIBE_INTERFACE_FONT": "unknown"}},
        ).json()

    assert set(body["rejected"]) == {"COSCRIBE_THEME", "COSCRIBE_INTERFACE_FONT"}
    assert not set(body["rejected"]) & set(dotenv_values(tmp_path / ".env"))


def test_push_notification_reaches_the_desktop_app_with_the_conversation_title(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    call = _tool_call("call_1", "PushNotification", {"message": "The deck is ready."})
    fake_model = FakeToolCallingChatModel(
        responses=[AIMessage(content="", tool_calls=[call]), AIMessage(content="done")]
    )
    state_dir = _settings(tmp_path).state_dir
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        state_dir.mkdir(parents=True, exist_ok=True)
        (state_dir / "t_notify.title").write_text("Q3 deck", encoding="utf-8")
        queue = client.portal.call(client.app.state.background_events.subscribe)
        with client.websocket_connect("/ws/t_notify") as ws:
            ws.receive_json()  # state
            ws.receive_json()  # history
            ws.send_json({"type": "user_message", "text": "make the deck"})
            _receive_until(ws, "tasks_changed")
        event = client.portal.call(queue.get_nowait)

    assert event == {
        "type": "background_run_completed",
        "kind": "agent",
        "status": "completed",
        "title": "Q3 deck",
        "thread_id": "t_notify",
        "body": "The deck is ready.",
    }
    result = [m for m in fake_model.received[-1] if isinstance(m, ToolMessage)][-1]
    assert '"sent": true' in str(result.content)


async def test_run_viewport_does_not_grant_site_access(tmp_path: Path) -> None:
    from coscribe.tools import ScheduledTriggerStore, create_trigger, patch_trigger
    from coscribe.web.routes.internal import _with_viewport

    store = ScheduledTriggerStore(tmp_path)
    size = {"width": 1366, "height": 768}
    task = create_trigger(
        store, name="Report", kind="daily", at="09:00", prompt="Open today's report",
        browser_viewport=size,
    )
    _, run, _ = store.start_run(task.trigger_id, "scheduled")
    active: dict[str, dict[str, int] | None] = {}
    args = {"browser_sites": {"example.com": "block"}}
    cmd = {"id": "1", "thread_id": run.thread_id, "action": "navigate", "args": args}
    patch_trigger(store, task.trigger_id, {"browser_viewport": {"width": 1600, "height": 900}})
    expected = {**cmd, "browser_viewport": size}
    assert await _with_viewport(cmd, store, active) == expected
    assert "saved_workflow" not in args
    assert await _with_viewport(cmd, ScheduledTriggerStore(tmp_path), {}) == expected
    for thread in ("regular-chat", "scheduled-legacy", "scheduled-unknown-run"):
        chat = {**cmd, "thread_id": thread}
        assert await _with_viewport(chat, store, active) == chat
    end = {"id": "", "thread_id": run.thread_id, "action": "activity", "args": {"active": False}}
    assert await _with_viewport(end, store, active) == end
    assert run.thread_id not in active
    store.finish_run(task.trigger_id, run.run_id, "completed")
    assert await _with_viewport(cmd, store, active) == cmd


def test_viewport_reaches_desktop_when_all_step_workers_are_waiting(tmp_path: Path) -> None:
    from concurrent.futures import ThreadPoolExecutor

    from coscribe.tools import ScheduledTriggerStore, create_trigger
    from coscribe.tools.web.browser import BrowserHost
    from coscribe.web.routes.internal import _with_viewport

    store = ScheduledTriggerStore(tmp_path)
    size = {"width": 1440, "height": 900}
    task = create_trigger(
        store, name="Daily", kind="daily", at="09:00", prompt="Read the report",
        browser_viewport=size,
    )
    _, run, _ = store.start_run(task.trigger_id, "scheduled")

    async def exercise() -> None:
        # One real browser step fills this loop's executor until the desktop replies.
        asyncio.get_running_loop().set_default_executor(ThreadPoolExecutor(max_workers=1))
        host = BrowserHost()
        outbox = host.attach()
        step = asyncio.create_task(asyncio.to_thread(host.call, "snapshot", {}, run.thread_id))
        try:
            async with asyncio.timeout(3):
                request = await outbox.get()
                command = await _with_viewport(request, store, {})
                assert command["browser_viewport"] == size
                host.resolve(command["id"], {"ok": True, "result": {"title": "Report"}})
                assert await step == {"title": "Report"}
        finally:
            host.detach(outbox)
            await asyncio.gather(step, return_exceptions=True)

    asyncio.run(exercise())

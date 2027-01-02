# ruff: noqa: E402
"""Web tests: scheduled tasks and workflows."""

import json
import os
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest

pytest.importorskip("langgraph", reason="needs the langgraph_spike extra installed")

from langchain_core.messages import (
    AIMessage,
    HumanMessage,
    ToolMessage,
)

from coscribe.conversation.agent_assembly import UNATTENDED_MAX_TURNS, AgentAssembly
from coscribe.tools import ScheduledTriggerStore, create_trigger, patch_trigger
from coscribe.web import app as web_app
from coscribe.web.routes.settings import environments as settings_routes
from coscribe.web.schemas import ScriptEnvPackageInstall

from ..test_web_routes import _flatten
from .helpers import (
    _NOTES_WORKFLOW,
    FakeToolCallingChatModel,
    _client_lg,
    _create_workflow_task,
    _receive_until,
    _run_turn,
    _settings,
    _structured,
    _stub_script_env,
    _tool_call,
    _wait_for_run_status,
)


@pytest.mark.parametrize(
    ("thread_id", "configured", "cap"),
    [
        ("t1", None, None),
        ("t1", 8, 8),
        ("scheduled-gone-r1", None, UNATTENDED_MAX_TURNS),
        ("scheduled-gone-r1", 8, UNATTENDED_MAX_TURNS),
    ],
)
def test_a_conversation_has_no_cap_unless_one_is_set_and_a_run_always_has_one(
    tmp_path: Path, thread_id: str, configured: int | None, cap: int | None
) -> None:
    settings = SimpleNamespace(max_turns=configured, state_dir=tmp_path)
    host = SimpleNamespace(thread_id=thread_id, settings=settings)
    assert AgentAssembly(cast(Any, host))._max_turns() == cap


def test_a_run_is_capped_at_the_number_its_task_is_saved_with(tmp_path: Path) -> None:
    store = ScheduledTriggerStore(tmp_path)
    task = create_trigger(store, name="Daily", kind="manual", at="", prompt="Go", max_steps=40)
    assert create_trigger(store, name="B", kind="manual", at="", prompt="Go").max_steps == 150
    settings = SimpleNamespace(max_turns=8, state_dir=tmp_path)
    host = SimpleNamespace(thread_id=f"scheduled-{task.trigger_id}-r1", settings=settings)
    assert AgentAssembly(cast(Any, host))._max_turns() == 40

    kept = patch_trigger(store, task.trigger_id, {"name": "Each day"})
    assert kept.max_steps == 40
    assert patch_trigger(store, task.trigger_id, {"max_steps": 300}).max_steps == 300
    for wrong in (0, 1001, True, "many"):
        with pytest.raises(ValueError, match="max_steps"):
            patch_trigger(store, task.trigger_id, {"max_steps": wrong})
    assert store.load(task.trigger_id).max_steps == 300  # type: ignore[union-attr]


def test_max_turns_ends_the_run_gracefully_instead_of_looping_forever(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Settings.max_turns used to have no runtime_lg equivalent at all (see
    config.py's docstring / runtime_lg/README.md's "audit + delete old
    runtime" section) -- a model that keeps calling tools forever would
    never stop. Wired via ModelCallLimitMiddleware(run_limit=max_turns,
    exit_behavior="end"): with max_turns=2 and a model that always proposes
    a tool call, the model must only ever be invoked twice -- a third call
    would IndexError against this fake's two-item `responses` list, proving
    the cap didn't hold (pytest would report that error, not a clean
    assertion failure, but it would still fail the test either way).

    Also exercises a real bug this test caught along the way: the
    middleware's own injected "limit exceeded" message arrives through
    astream(stream_mode=["messages"]) as one complete AIMessage, not an
    AIMessageChunk (it's added directly by a before_model hook, never
    actually streamed from a model) -- _stream_turn originally only handled
    AIMessageChunk/ToolMessage, so this text was silently dropped and the
    turn ended with a blank "[no reply -- ...]" instead of telling the user
    why it stopped. Fixed by adding an AIMessage branch to _stream_turn."""
    fake_model = FakeToolCallingChatModel(
        responses=[
            AIMessage(content="", tool_calls=[_tool_call(f"call_{i}", "Glob", {})])
            for i in range(2)
        ]
    )
    with _client_lg(tmp_path, monkeypatch, fake_model, max_turns=2) as client:
        with client.websocket_connect("/ws/t_max_turns") as ws:
            ws.receive_json()  # state
            ws.receive_json()  # history
            ws.send_json({"type": "user_message", "text": "loop forever"})
            messages = _receive_until(ws, "tasks_changed")

    assert not any(m["type"] == "error" for m in messages)
    agent_message = next(m for m in messages if m["type"] == "agent_message")
    assert agent_message["text"] == "Model call limits exceeded: turn limit (2/2)"


def test_wake_poll_loop_starts_and_cancels_cleanly_on_shutdown(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Structural check for web/app.py's lifespan-owned background poll
    loop (see runtime_lg/selfwake.py's poll_due_wakes -- functional
    coverage of poll_due_wakes itself lives in test_selfwake_resume.py,
    driven directly without the FastAPI/WebSocket layer around it). Stubs
    poll_due_wakes to just count calls, and sets wake_poll_seconds to 0 so
    the loop iterates as fast as the event loop lets it during the brief
    window the client is open -- confirms the loop actually runs (not just
    that it doesn't crash), and that TestClient.__exit__ (which runs the
    lifespan's shutdown half, cancelling the loop task) completes without
    raising -- a leaked/never-cancelled task or an unhandled
    CancelledError would surface as a test failure here."""
    calls = 0

    async def _counting_poll_due_wakes(state_dir: Any, get_session: Any) -> list[Any]:
        nonlocal calls
        calls += 1
        return []

    monkeypatch.setattr(web_app, "poll_due_wakes", _counting_poll_due_wakes)
    fake_model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake_model, wake_poll_seconds=0) as client:
        time.sleep(0.05)
        client.get("/api/tools")  # any request -- just keeps the client's event loop alive

    assert calls > 0


def test_wake_poll_loop_publishes_background_events_for_fired_wakes_and_triggers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The desktop shell's tray notification (office-agent-desktop) needs
    a channel outside any browser WebSocket to learn a background/
    scheduled run finished -- background_events.py's BackgroundEventBus,
    fed from _wake_poll_loop's own return values from poll_due_wakes/
    poll_due_scheduled_tasks (see that loop's own comments), and exposed
    as app.state.background_events for exactly this kind of test. Reaches
    it via client.portal (the same anyio BlockingPortal TestClient itself
    uses to run the app's event loop) rather than the real /internal/
    events SSE endpoint: that endpoint's response never completes by
    design (a persistent stream), and starlette's synchronous TestClient
    only ever returns a response once the ASGI app's call finishes --
    confirmed live, driving it through actual HTTP here just hangs
    forever. The endpoint itself is covered separately, structurally,
    below."""
    import types

    async def _fake_poll_due_wakes(state_dir: Any, get_session: Any) -> list[Any]:
        return [types.SimpleNamespace(reason="research done", thread_id="thread-a")]

    from coscribe.tools.bookkeeping.scheduled_tasks import ScheduledTriggerStore, create_trigger

    store = ScheduledTriggerStore(tmp_path / "state")
    digest = create_trigger(store, name="daily digest", kind="manual", at="", prompt="p")
    _, fired_run, _ = store.start_run(digest.trigger_id, "scheduled")
    store.finish_run(digest.trigger_id, fired_run.run_id, "failed", "no network")

    async def _fake_poll_due_scheduled_tasks(
        state_dir: Any,
        get_session: Any,
        on_pruned: Any = None,
        on_ended: Any = None,
        connector_tools: Any = None,
    ) -> list[Any]:
        return [store.load(digest.trigger_id)]

    monkeypatch.setattr(web_app, "poll_due_wakes", _fake_poll_due_wakes)
    monkeypatch.setattr(web_app, "poll_due_scheduled_tasks", _fake_poll_due_scheduled_tasks)
    fake_model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake_model, wake_poll_seconds=0) as client:
        bus = client.app.state.background_events
        queue = client.portal.call(bus.subscribe)
        first = client.portal.call(queue.get)
        second = client.portal.call(queue.get)

    events = {(e["kind"], e["status"], e["title"], e["thread_id"]) for e in (first, second)}
    assert events == {
        ("wake", "completed", "research done", "thread-a"),
        ("scheduled_task", "failed", "daily digest", fired_run.thread_id),
    }


def test_script_env_package_install_does_not_block_the_event_loop(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Regression test for a real, live-reported bug: this endpoint used
    to call install_package directly inside its `async def` handler, which
    runs the blocking subprocess.run wait *on the single asyncio event
    loop* -- freezing every other request this process serves for as long
    as pip takes, not just this one response. Live symptom: after setting
    a new interpreter override (which deletes the existing venv, see
    set_interpreter_override) and clicking Add on a package, the whole
    app looked dead -- Settings' other tabs came back empty, and a chat
    message sent over the WebSocket got no response at all.

    Proven here by making install_package block on an event (standing in
    for a real multi-minute pip subprocess) and confirming a concurrent,
    unrelated request still completes while it is blocked instead of
    queuing behind it -- no wall-clock bound, so a slow runner cannot fail
    it. Only possible if the slow call is
    actually offloaded to a thread (asyncio.to_thread) rather than
    awaited inline on the same loop. Uses client.portal (the anyio
    BlockingPortal TestClient itself runs the app's event loop through --
    see test_wake_poll_loop_publishes_background_events_for_fired_wakes_
    and_triggers' docstring for the same idiom) to genuinely run the slow
    call concurrently with a normal client.get, rather than TestClient's
    usual one-request-at-a-time synchronous dispatch."""

    started = threading.Event()
    release = threading.Event()
    install_timed_out: list[bool] = []

    def _slow_install(state_dir: Path, name: str) -> dict[str, object]:
        started.set()
        # If the loop were blocked, the unrelated request below could only finish after this
        # times out, which the flag then shows.
        install_timed_out.append(not release.wait(timeout=3))
        return {"success": True, "error": None}

    monkeypatch.setattr(settings_routes, "install_package", _slow_install)
    fake_model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        route = next(
            r
            for r in _flatten(client.app.routes)
            if getattr(r, "path", None) == "/api/script-env/packages"
            and "POST" in (r.methods or set())
        )
        slow_future = client.portal.start_task_soon(
            route.endpoint, ScriptEnvPackageInstall(package="six")
        )
        assert started.wait(timeout=5)
        fast_response = client.get("/api/tools")
        release.set()
        slow_result = slow_future.result(timeout=5)

    assert fast_response.status_code == 200
    assert install_timed_out == [False]  # the request finished while the install still waited
    assert slow_result == {"success": True, "error": None}


def test_get_scheduled_tasks_endpoint_lists_saved_triggers_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coscribe.tools.bookkeeping.scheduled_tasks import (
        ScheduledTrigger,
        ScheduledTriggerStore,
        ScheduleRule,
    )

    store = ScheduledTriggerStore(tmp_path / "state")
    store.save(
        ScheduledTrigger(
            trigger_id="trig-1",
            name="Daily standup notes",
            schedule=ScheduleRule(kind="daily", at="09:00"),
            enabled=True,
            created_at="2026-01-01T00:00:00",
            next_run_at="2026-01-02T09:00:00",
            prompt="Summarize yesterday",
        )
    )
    fake_model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        response = client.get("/api/scheduled-tasks")

    assert response.status_code == 200
    [trigger] = response.json()
    assert trigger["trigger_id"] == "trig-1"
    assert trigger["name"] == "Daily standup notes"


def test_run_now_returns_at_once_and_the_run_finishes_in_the_background_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_model = FakeToolCallingChatModel(responses=[AIMessage(content="report written")])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        created = client.post(
            "/api/scheduled-tasks",
            json={"name": "Report", "kind": "manual", "at": "", "prompt": "Write the report"},
        ).json()
        response = client.post(f"/api/scheduled-tasks/{created['trigger_id']}/run")
        body = response.json()
        run = _wait_for_run_status(client, created["trigger_id"], body["run"]["run_id"])

        with client.websocket_connect(f"/ws/{body['run']['thread_id']}") as ws:
            state = ws.receive_json()
            history = ws.receive_json()

    assert response.status_code == 200
    assert body["run"]["status"] == "running"
    assert body["run"]["source"] == "manual"
    assert run["status"] == "completed"
    assert state["turn_in_flight"] is False
    assert history["entries"][0]["kind"] == "user"
    assert history["entries"][0]["text"].startswith('[Scheduled run of "Report"')
    from datetime import datetime

    reply = history["entries"][-1]
    assert datetime.fromisoformat(reply["sent_at"]).tzinfo is not None
    assert reply == {"kind": "agent", "text": "report written", "sent_at": reply["sent_at"]}


def test_deleting_a_task_deletes_its_run_conversations_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_model = FakeToolCallingChatModel(responses=[AIMessage(content="done")])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        created = client.post(
            "/api/scheduled-tasks",
            json={"name": "Temp", "kind": "manual", "at": "", "prompt": "Do it"},
        ).json()
        run = client.post(f"/api/scheduled-tasks/{created['trigger_id']}/run").json()["run"]
        # Deleting while the run still writes its checkpoints would bring the conversation back.
        finished = _wait_for_run_status(client, created["trigger_id"], run["run_id"])
        assert finished["status"] != "running"

        assert client.delete(f"/api/scheduled-tasks/{created['trigger_id']}").status_code == 200
        with client.websocket_connect(f"/ws/{run['thread_id']}") as ws:
            ws.receive_json()  # state
            history = ws.receive_json()

    assert history["entries"] == []


def test_startup_sweeps_run_conversations_no_task_lists_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A task deleted without a checkpointer at hand (the model's
    DeleteScheduledTask) leaves its run conversations behind; the next
    startup removes them and keeps every run a task still lists."""
    from coscribe.tools.bookkeeping.scheduled_tasks import ScheduledTriggerStore

    fake_model = FakeToolCallingChatModel(
        responses=[AIMessage(content="done"), AIMessage(content="done")]
    )
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        runs = {}
        for name in ("Keep", "Drop"):
            created = client.post(
                "/api/scheduled-tasks",
                json={"name": name, "kind": "manual", "at": "", "prompt": "Do it"},
            ).json()
            run = client.post(f"/api/scheduled-tasks/{created['trigger_id']}/run").json()["run"]
            _wait_for_run_status(client, created["trigger_id"], run["run_id"])
            runs[name] = (created["trigger_id"], run["thread_id"])
    ScheduledTriggerStore(tmp_path / "state").delete(runs["Drop"][0])

    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        histories = {}
        for name, (_, thread_id) in runs.items():
            with client.websocket_connect(f"/ws/{thread_id}") as ws:
                ws.receive_json()  # state
                histories[name] = ws.receive_json()["entries"]

    assert histories["Keep"] != []
    assert histories["Drop"] == []


def test_scheduled_task_notes_endpoints_lg(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from coscribe.tools.bookkeeping.scheduled_tasks import MAX_NOTES_CHARS

    fake_model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        created = client.post(
            "/api/scheduled-tasks",
            json={"name": "N", "kind": "manual", "at": "", "prompt": "p"},
        ).json()
        url = f"/api/scheduled-tasks/{created['trigger_id']}/notes"
        empty = client.get(url).json()
        saved = client.put(url, json={"notes": "  left off at page 3  "}).json()
        too_long = client.put(url, json={"notes": "x" * (MAX_NOTES_CHARS + 1)})
        missing = client.get("/api/scheduled-tasks/nope/notes")

    assert created["notes_enabled"] is True
    assert empty == {"notes": ""}
    assert saved == {"notes": "left off at page 3"}
    assert too_long.status_code == 400
    assert missing.status_code == 404


@pytest.mark.parametrize("proposal", [{}, {"browser_viewport": {"width": 1366, "height": 768}}])
def test_create_scheduled_task_is_a_draft_the_user_reviews_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, proposal: dict
) -> None:
    """The model's CreateScheduledTask call never creates anything
    itself: the user gets the draft, saves (or dismisses) it from the UI,
    and their answer becomes the tool's result."""
    from coscribe.tools.bookkeeping.scheduled_tasks import ScheduledTriggerStore

    draft_args = {
        "name": "Weekly export", "kind": "weekly", "at": "09:00", "prompt": "Export", **proposal,
    }
    fake_model = FakeToolCallingChatModel(
        responses=[
            AIMessage(
                content="", tool_calls=[_tool_call("d1", "CreateScheduledTask", draft_args)]
            ),
            AIMessage(content="Saved it."),
        ]
    )
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        with client.websocket_connect("/ws/t_draft") as ws:
            ws.receive_json()  # state
            ws.receive_json()  # history
            ws.send_json({"type": "user_message", "text": "make this weekly"})
            draft = _receive_until(ws, "task_draft_required")[-1]
            ws.send_json(
                {
                    "type": "question_response",
                    "id": draft["id"],
                    "answer": 'Saved as scheduled task "Weekly export".',
                }
            )
            messages = _receive_until(ws, "tasks_changed")

    assert draft["draft"] == draft_args
    assert not any(m["type"] == "tool_result" for m in messages)
    tool_message = next(m for m in fake_model.received[-1] if isinstance(m, ToolMessage))
    assert tool_message.content == 'Saved as scheduled task "Weekly export".'
    assert ScheduledTriggerStore(tmp_path / "state").list_all() == []


def test_saveworkflow_asks_the_model_to_draft_a_task_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_model = FakeToolCallingChatModel(responses=[AIMessage(content="drafting")])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        with client.websocket_connect("/ws/t_saveworkflow") as ws:
            ws.receive_json()  # state
            ws.receive_json()  # history
            ws.send_json({"type": "user_message", "text": "/saveworkflow"})
            usage = ws.receive_json()
            ws.send_json({"type": "user_message", "text": "/saveworkflow Monthly close"})
            _receive_until(ws, "tasks_changed")

    assert usage == {"type": "error", "message": "Usage: /saveworkflow <name>"}
    [human] = [m for m in fake_model.received[-1] if isinstance(m, HumanMessage)]
    assert 'named "Monthly close"' in str(human.content)
    assert "CreateScheduledTask" in str(human.content)


def test_create_scheduled_task_endpoint_persists_a_prompt_backed_trigger_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coscribe.tools.bookkeeping.scheduled_tasks import ScheduledTriggerStore

    fake_model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        response = client.post(
            "/api/scheduled-tasks",
            json={
                "name": "Daily standup notes",
                "kind": "daily",
                "at": "09:00",
                "prompt": "Summarize yesterday",
            },
        )

    assert response.status_code == 200
    body = response.json()
    assert body["name"] == "Daily standup notes"
    assert body["enabled"] is True
    resolved = ScheduledTriggerStore(tmp_path / "state").load(body["trigger_id"])
    assert resolved is not None
    assert resolved.prompt == "Summarize yesterday"


def test_create_scheduled_task_endpoint_rejects_invalid_payload_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        response = client.post(
            "/api/scheduled-tasks",
            json={"name": "x", "kind": "daily", "at": "09:00", "prompt": "  "},
        )

    assert response.status_code == 400
    assert "error" in response.json()


def test_pause_and_resume_scheduled_task_endpoints_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coscribe.tools.bookkeeping.scheduled_tasks import ScheduledTriggerStore

    fake_model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        created = client.post(
            "/api/scheduled-tasks",
            json={"name": "x", "kind": "daily", "at": "09:00", "prompt": "p"},
        ).json()

        paused = client.post(f"/api/scheduled-tasks/{created['trigger_id']}/pause")
        assert paused.status_code == 200
        assert paused.json()["enabled"] is False

        resumed = client.post(f"/api/scheduled-tasks/{created['trigger_id']}/resume")
        assert resumed.status_code == 200
        assert resumed.json()["enabled"] is True

    assert ScheduledTriggerStore(tmp_path / "state").load(created["trigger_id"]) is not None


def test_pause_scheduled_task_endpoint_unknown_id_404s_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        response = client.post("/api/scheduled-tasks/nope/pause")

    assert response.status_code == 404


def test_delete_scheduled_task_endpoint_lg(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from coscribe.tools.bookkeeping.scheduled_tasks import ScheduledTriggerStore

    fake_model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        created = client.post(
            "/api/scheduled-tasks",
            json={"name": "x", "kind": "daily", "at": "09:00", "prompt": "p"},
        ).json()

        response = client.delete(f"/api/scheduled-tasks/{created['trigger_id']}")

    assert response.status_code == 200
    assert response.json() == {"deleted": created["trigger_id"]}
    assert ScheduledTriggerStore(tmp_path / "state").load(created["trigger_id"]) is None


def test_running_task_stays_addressable_until_stopped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import asyncio
    import threading

    from coscribe.runtime_lg import scheduled_tasks

    started = threading.Event()

    async def wait_for_stop(*args: Any) -> None:
        started.set()
        await asyncio.Event().wait()

    monkeypatch.setattr(scheduled_tasks, "_run_in_session", wait_for_stop)
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        created = client.post(
            "/api/scheduled-tasks", json={"name": "Busy", "kind": "manual", "at": "", "prompt": "p"}
        ).json()
        task = created["trigger_id"]
        url = f"/api/scheduled-tasks/{task}"
        run = client.post(f"{url}/run").json()["run"]["run_id"]
        assert started.wait(5)
        assert client.delete(url).status_code == 409
        assert client.post(f"{url}/runs/{run}/stop").status_code == 200
        assert _wait_for_run_status(client, task, run)["status"] == "stopped"
        assert client.delete(url).status_code == 200


def test_delete_scheduled_task_endpoint_unknown_id_404s_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        response = client.delete("/api/scheduled-tasks/nope")

    assert response.status_code == 404


def test_a_task_id_that_could_leave_the_store_404s_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        deleted = client.delete("/api/scheduled-tasks/..%5C..%5Csecret")
        fetched = client.get("/api/scheduled-tasks/..%5C..%5Csecret/notes")

    assert deleted.status_code == 404 and fetched.status_code == 404


def test_get_threads_endpoint_excludes_scheduled_task_threads_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A fired Scheduled Task's own dedicated conversation (thread_id
    "scheduled-<trigger_id>", see tools/bookkeeping/scheduled_tasks.py's
    SCHEDULED_THREAD_PREFIX) has its own surface in the frontend's
    Scheduled section -- it must not also show up in the ordinary chat
    sidebar's session list once its first turn writes a checkpoint,
    per an explicit request that the two stay separate."""
    # One response per turn -- two separate websocket connections below
    # each run their own turn against the same fake_model.
    fake_model = FakeToolCallingChatModel(
        responses=[AIMessage(content="hi"), AIMessage(content="hi again")]
    )
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        with client.websocket_connect("/ws/t_ordinary") as ws:
            ws.receive_json()  # state
            ws.receive_json()  # history
            ws.send_json({"type": "user_message", "text": "hello"})
            _receive_until(ws, "tasks_changed")

        with client.websocket_connect("/ws/scheduled-abc123") as ws:
            ws.receive_json()  # state
            ws.receive_json()  # history
            ws.send_json({"type": "user_message", "text": "do it"})
            _receive_until(ws, "tasks_changed")

        thread_ids = {t["thread_id"] for t in client.get("/api/threads").json()}

    assert "t_ordinary" in thread_ids
    assert "scheduled-abc123" not in thread_ids


def test_a_workflow_task_runs_waits_for_approval_and_finishes_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "workspace").mkdir()
    (tmp_path / "workspace" / "notes.txt").write_text("one two three", encoding="utf-8")
    fake_model = FakeToolCallingChatModel(responses=[_structured({"words": 3})])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        task = _create_workflow_task(client)
        assert task["workflow"]["steps"][0]["tool"] == "Read"
        started = client.post(f"/api/scheduled-tasks/{task['trigger_id']}/run", json={})
        run = started.json()["run"]
        parked = _wait_for_run_status(client, task["trigger_id"], run["run_id"])

        # Opening the run's thread like a conversation must leave it alone.
        with client.websocket_connect(f"/ws/{run['thread_id']}") as ws:
            ws.receive_json()  # state
            assert ws.receive_json()["entries"] == []

        answered = client.post(
            f"/api/scheduled-tasks/{task['trigger_id']}/runs/{run['run_id']}/answer",
            json={"approved": True},
        )
        finished = _wait_for_run_status(client, task["trigger_id"], run["run_id"])
        again = client.post(
            f"/api/scheduled-tasks/{task['trigger_id']}/runs/{run['run_id']}/answer",
            json={"approved": True},
        )

    assert parked["status"] == "needs_approval"
    assert [(s["step_id"], s["status"]) for s in parked["steps"]] == [
        ("read", "done"),
        ("count", "done"),
        ("sane", "done"),
        ("ok", "waiting"),
    ]
    assert parked["steps"][1]["output"] == {"words": 3}
    assert parked["steps"][3]["output"] == "3 words"
    assert answered.status_code == 200
    assert finished["status"] == "completed" and finished["error"] is None
    assert [s["status"] for s in finished["steps"]] == ["done"] * 5
    assert (tmp_path / "workspace" / "out.md").read_text(encoding="utf-8") == "3 words"
    assert again.status_code == 409


def test_a_failed_workflow_step_can_be_retried_from_an_earlier_one_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "workspace").mkdir()
    (tmp_path / "workspace" / "notes.txt").write_text("one two", encoding="utf-8")
    fake_model = FakeToolCallingChatModel(
        responses=[_structured({"words": 0}), _structured({"words": 2})]
    )
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        task = _create_workflow_task(client)
        run = client.post(f"/api/scheduled-tasks/{task['trigger_id']}/run", json={}).json()["run"]
        failed = _wait_for_run_status(client, task["trigger_id"], run["run_id"])
        client.post(
            f"/api/scheduled-tasks/{task['trigger_id']}/runs/{run['run_id']}/retry",
            json={"step_id": "count"},
        )
        waiting = _wait_for_run_status(client, task["trigger_id"], run["run_id"])

    assert failed["status"] == "failed"
    assert failed["error"] == "Has words: 1 of 1 checks failed"
    assert failed["steps"][2]["checks"] == [{"held": False, "left": 0, "right": 0}]
    assert waiting["status"] == "needs_approval"
    assert [(s["step_id"], s["status"]) for s in waiting["steps"]][1:] == [
        ("count", "done"),
        ("sane", "done"),
        ("ok", "waiting"),
    ]
    assert waiting["steps"][1]["output"] == {"words": 2}


def test_a_failed_workflow_run_is_looked_into_in_a_new_conversation_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "workspace").mkdir()
    (tmp_path / "workspace" / "notes.txt").write_text("one two", encoding="utf-8")
    fake_model = FakeToolCallingChatModel(
        responses=[
            AIMessage(content="Counted."),
            _structured({"words": 0}),
            AIMessage(content="The count step read an empty file."),
        ]
    )
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        with client.websocket_connect("/ws/t_source") as ws:
            ws.receive_json()  # state
            ws.receive_json()  # history
            ws.send_json({"type": "user_message", "text": "统计 notes.txt 的字数"})
            _receive_until(ws, "tasks_changed")
        response = client.post(
            "/api/scheduled-tasks",
            json={"name": "Word count", "kind": "manual", "at": "", "workflow": _NOTES_WORKFLOW,
                  "from_thread": "t_source"},
        )  # fmt: skip
        task = response.json()
        run = client.post(f"/api/scheduled-tasks/{task['trigger_id']}/run", json={}).json()["run"]
        failed = _wait_for_run_status(client, task["trigger_id"], run["run_id"])
        base = f"/api/scheduled-tasks/{task['trigger_id']}/runs/{run['run_id']}"
        not_going = client.post(f"{base}/stop")
        started = client.post(f"{base}/investigate", json={})
        thread_id = started.json()["thread_id"]
        # The investigation runs in the background. Opening its socket earlier can
        # replay just the prompt. An unwatched turn becomes ready after its final write.
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            statuses = client.get("/api/threads/status").json()["statuses"]
            if statuses.get(thread_id) == "ready":
                break
            time.sleep(0.05)
        else:
            pytest.fail(f"Investigation {thread_id} did not finish before replay")
        with client.websocket_connect(f"/ws/{thread_id}") as ws:
            # Another event can arrive before the history on a slower machine.
            history = _receive_until(ws, "history")[-1]["entries"]
        titles = {t["thread_id"]: t["preview"] for t in client.get("/api/threads").json()}

    assert task["source_thread"] == "t_source"
    assert failed["status"] == "failed"
    assert not_going.status_code == 409
    prompt = str(fake_model.received[2][-1].content)
    assert '[Look into a failed run of "Word count"' in prompt
    assert "Failed step: Has words (sane)" in prompt
    assert "What the user asked for when the task was made: 统计 notes.txt 的字数" in prompt
    assert history[0]["text"].startswith('[Look into a failed run of "Word count"')
    assert history[-1]["text"] == "The count step read an empty file."
    assert titles[thread_id] == "Look into: Word count"


def test_a_question_the_investigation_asks_reaches_a_tab_opened_after_it_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The investigation runs on its own, not on a tab's socket: closing the
    # tab that saw its question, or opening the thread only later, must not
    # leave it waiting on an answer nobody can give.
    (tmp_path / "workspace").mkdir()
    (tmp_path / "workspace" / "notes.txt").write_text("one two", encoding="utf-8")
    # remember waits for its answer; AskUserQuestion no longer does (decision 0060).
    ask = _tool_call("q1", "Remember", {"line": "Count words in notes.txt only."})
    fake_model = FakeToolCallingChatModel(
        responses=[
            _structured({"words": 0}),
            AIMessage(content="", tool_calls=[ask]),
            AIMessage(content="Fine, not saved."),
        ]
    )
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        response = client.post(
            "/api/scheduled-tasks",
            json={"name": "Word count", "kind": "manual", "at": "", "workflow": _NOTES_WORKFLOW},
        )
        task = response.json()
        run = client.post(f"/api/scheduled-tasks/{task['trigger_id']}/run", json={}).json()["run"]
        _wait_for_run_status(client, task["trigger_id"], run["run_id"])
        base = f"/api/scheduled-tasks/{task['trigger_id']}/runs/{run['run_id']}"
        thread_id = client.post(f"{base}/investigate", json={}).json()["thread_id"]
        deadline = time.time() + 5
        while len(fake_model.received) < 2 and time.time() < deadline:
            time.sleep(0.05)
        time.sleep(0.2)
        for _ in range(2):
            with client.websocket_connect(f"/ws/{thread_id}") as ws:
                question = _receive_until(ws, "question_required")[-1]
        with client.websocket_connect(f"/ws/{thread_id}") as ws:
            replay = _receive_until(ws, "question_required")
            ws.send_json(
                {"type": "question_response", "id": question["id"], "answers": ["Don't save"]}
            )
            deadline = time.time() + 5
            while len(fake_model.received) < 3 and time.time() < deadline:
                time.sleep(0.05)
            at_poll_end = len(fake_model.received)

    assert "Count words in notes.txt only." in json.dumps(question)
    # No further receive after answering. The final turn status is unknown.
    count = len(fake_model.received)
    if count < 3 or not fake_model.received[2]:
        reason = "third request missing" if count < 3 else "third request has no messages"
        pytest.fail(
            f"Investigation after question_response: {reason}, "
            f"received_at_poll_end={at_poll_end}, received_after_close={count}, "
            f"same_question={replay[-1]['id'] == question['id']}, "
            f"error_before_answer={any(event['type'] == 'error' for event in replay)}, "
            "final_status=unobserved"
        )
    assert "didn't save" in str(fake_model.received[2][-1].content)


def test_a_failed_run_of_a_task_set_to_is_looked_into_and_announced_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "workspace").mkdir()
    (tmp_path / "workspace" / "notes.txt").write_text("one two", encoding="utf-8")
    fake_model = FakeToolCallingChatModel(
        responses=[
            _structured({"words": 0}),
            AIMessage(
                content="", tool_calls=[_tool_call("c1", "TestWorkflow", {"task_id": "gone"})]
            ),
            AIMessage(
                content="",
                tool_calls=[
                    _tool_call("c2", "TestWorkflow", {"task_id": "gone", "send_for_real": True})
                ],
            ),
            AIMessage(content="The file was empty."),
        ]
    )
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        task = _create_workflow_task(client)
        patched = client.patch(
            f"/api/scheduled-tasks/{task['trigger_id']}", json={"auto_investigate": True}
        ).json()
        bus = client.app.state.background_events
        queue = client.portal.call(bus.subscribe)
        run = client.post(f"/api/scheduled-tasks/{task['trigger_id']}/run", json={}).json()["run"]
        event = client.portal.call(queue.get)
        deadline = time.time() + 30
        while len(fake_model.received) < 4 and time.time() < deadline:
            time.sleep(0.05)
        failed = _wait_for_run_status(client, task["trigger_id"], run["run_id"])
        # The model's last call starting doesn't mean its reply is saved
        # yet: read the history again until it is. The limit only stops a
        # hang; a slow runner gets its own full allowance.
        history: list[dict[str, Any]] = []
        history_deadline = time.time() + 30
        while time.time() < history_deadline:
            with client.websocket_connect(f"/ws/{event['thread_id']}") as ws:
                # The conversation may still be finishing its reply, so live
                # events can come before the history does.
                messages = [ws.receive_json() for _ in range(2)]
                while not any(m.get("type") == "history" for m in messages):
                    messages.append(ws.receive_json())
                history = next(m for m in messages if m.get("type") == "history")["entries"]
            if any(e.get("text") == "The file was empty." for e in history):
                break
            time.sleep(0.1)

    assert patched["auto_investigate"] is True
    assert event["status"] == "failed" and event["title"] == "Word count"
    assert event["body"] == (
        "Failed -- Has words: 1 of 1 checks failed. Coscribe is looking into it."
    )
    assert failed["investigation"] == event["thread_id"]
    assert '[Look into a failed run of "Word count"' in str(fake_model.received[1][-1].content)
    # Nobody is there to approve the reproduction, and it didn't wait.
    tested, for_real = [e for e in history if e.get("tool_name") == "TestWorkflow"]
    assert tested["result"] == {
        "status": "failed",
        "error": "There's no scheduled task with id 'gone'.",
    }
    # Nor is anyone there to agree that a test may submit or send for real.
    assert for_real["result"]["status"] == "refused"
    assert any(e.get("text") == "The file was empty." for e in history)


def test_a_workflow_task_with_a_bad_reference_is_refused_with_the_step_named_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    broken = json.loads(json.dumps(_NOTES_WORKFLOW))
    broken["steps"][2]["conditions"][0]["left"] = {"ref": "taly.words"}
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        response = client.post(
            "/api/scheduled-tasks",
            json={"name": "Broken", "kind": "manual", "at": "", "workflow": broken},
        )

    assert response.status_code == 400
    assert "step 3 ('Has words') reads 'taly.words'" in response.json()["error"]


def test_a_workflow_run_thread_is_never_driven_as_a_conversation_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "workspace").mkdir()
    (tmp_path / "workspace" / "notes.txt").write_text("a b", encoding="utf-8")
    fake_model = FakeToolCallingChatModel(responses=[_structured({"words": 2})])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        task = _create_workflow_task(client)
        run = client.post(f"/api/scheduled-tasks/{task['trigger_id']}/run", json={}).json()["run"]
        _wait_for_run_status(client, task["trigger_id"], run["run_id"])
        with client.websocket_connect(f"/ws/{run['thread_id']}") as ws:
            ws.receive_json()  # state
            ws.receive_json()  # history
            ws.send_json({"type": "user_message", "text": "hello?"})
            error = _receive_until(ws, "error")[-1]
        # The pending approval survived the connection, untouched.
        client.post(
            f"/api/scheduled-tasks/{task['trigger_id']}/runs/{run['run_id']}/answer",
            json={"approved": True},
        )
        finished = _wait_for_run_status(client, task["trigger_id"], run["run_id"])

    assert error["message"] == "A workflow run doesn't take messages."
    assert fake_model.i == 1  # only the workflow's own model step
    assert finished["status"] == "completed"


def test_a_workflow_runs_activity_comes_from_its_steps_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "workspace").mkdir()
    (tmp_path / "workspace" / "notes.txt").write_text("a b", encoding="utf-8")
    fake_model = FakeToolCallingChatModel(responses=[_structured({"words": 2})])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        task = _create_workflow_task(client)
        run = client.post(f"/api/scheduled-tasks/{task['trigger_id']}/run", json={}).json()["run"]
        _wait_for_run_status(client, task["trigger_id"], run["run_id"])
        client.post(
            f"/api/scheduled-tasks/{task['trigger_id']}/runs/{run['run_id']}/answer",
            json={"approved": True},
        )
        _wait_for_run_status(client, task["trigger_id"], run["run_id"])
        activity = client.get(f"/api/threads/{run['thread_id']}/activity").json()

    assert [o["path"] for o in activity["outputs"]] == ["out.md"]
    assert {t["name"]: t["count"] for t in activity["tools"]} == {"Read": 1, "Write": 1}
    assert activity["tasks"] == []


def test_run_file_history_survives_failure_and_workflow_changes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _stub_script_env(monkeypatch)
    project = tmp_path / "procurement"
    next_project = tmp_path / "other-project"
    for folder in (project, next_project):
        folder.mkdir()
    quote = project / "quote.txt"
    quote.write_text("120", encoding="utf-8")
    (project / "shared.md").write_text("before", encoding="utf-8")
    steps = [
        {
            "id": "read",
            "kind": "tool",
            "title": "Read quote",
            "tool": "Read",
            "args": {"path": "quote.txt"},
        },
        {
            "id": "write",
            "kind": "tool",
            "title": "Update workbook",
            "tool": "Write",
            "args": {"path": "shared.md", "content": "after"},
        },
        {
            "id": "script",
            "kind": "script",
            "title": "Write report",
            "code": "from pathlib import Path\n"
            "Path('report.md').write_text('report', encoding='utf-8')\n"
            "raise ValueError('failed after saving')",
        },
    ]
    with _client_lg(
        tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[]), wake_poll_seconds=1,
    ) as client:
        original = client.post(
            "/api/environments",
            json={"name": "Procurement", "folders": [str(project)]},
        ).json()
        other = client.post(
            "/api/environments",
            json={"name": "Other", "folders": [str(next_project)]},
        ).json()
        created = client.post(
            "/api/scheduled-tasks",
            json={
                "name": "Procurement report",
                "kind": "manual",
                "at": "",
                "environment": original["id"],
                "workflow": {"steps": steps},
            },
        )
        assert created.status_code == 200, created.text
        task = created.json()["trigger_id"]
        url = f"/api/scheduled-tasks/{task}"
        run = client.post(f"{url}/run").json()["run"]
        assert run["workspace_id"] == original["id"]
        assert _wait_for_run_status(client, task, run["run_id"])["status"] == "failed"

        # The real scheduler starts a second run from the saved workspace.
        assert client.patch(url, json={"kind": "daily", "at": "23:59"}).status_code == 200
        store = ScheduledTriggerStore(tmp_path / "state")
        due = store.load(task)
        assert due is not None
        due.next_run_at = "2000-01-01T00:00:00"
        store.save(due)
        deadline = time.monotonic() + 10
        scheduled = None
        while time.monotonic() < deadline:
            current = store.load(task)
            assert current is not None
            scheduled = next((row for row in current.runs if row.source == "scheduled"), None)
            if scheduled is not None:
                break
            time.sleep(0.05)
        assert scheduled is not None
        automatic = _wait_for_run_status(client, task, scheduled.run_id)
        assert automatic["source"] == "scheduled" and automatic["workspace_id"] == original["id"]
        assert automatic["steps"][0]["file_activity"] == [{"path": str(quote), "action": "read"}]


        changed = client.patch(
            url,
            json={
                "environment": other["id"],
                "workflow": {"steps": [steps[0]]},
            },
        )
        assert changed.status_code == 200, changed.text
        thread = f"/api/threads/{run['thread_id']}"
        activity = client.get(f"{thread}/activity").json()
        assert {file["name"]: file["action"] for file in activity["run_files"]} == {
            "quote.txt": "read",
            "shared.md": "edited",
            "report.md": "created",
        }
        assert client.get(f"{thread}/workspace/0/raw/report.md").text == "report"
        assert not (next_project / "report.md").exists()
        (project / "report.md").unlink()
        archived = client.get(f"{thread}/activity").json()["run_files"]
        assert not next(file for file in archived if file["name"] == "report.md")["exists"]
        assert (
            client.get(f"{thread}/files/download", params={"path": "report.md"}).status_code == 404
        )

        # Moving the original workspace removes the old root from the run's current access.
        moved = client.put(
            f"/api/environments/{original['id']}",
            json={
                "folders": [str(next_project)],
            },
        )
        assert moved.status_code == 200, moved.text
        assert client.get(f"{thread}/workspace/0/raw/quote.txt").status_code == 404
        assert (
            client.get(f"{thread}/files/download", params={"path": str(quote)}).status_code == 404
        )
        assert not any(
            file["exists"] for file in client.get(f"{thread}/activity").json()["run_files"]
        )


def test_workflow_draft_distills_the_threads_tool_calls_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coscribe.tools.bookkeeping.scheduled_tasks import ScheduledTriggerStore

    (tmp_path / "workspace").mkdir()
    (tmp_path / "workspace" / "input.txt").write_text("data", encoding="utf-8")
    draft = {
        "name": "Read the input",
        "workflow": {
            "inputs": [{"name": "path", "default": "input.txt"}],
            "steps": [
                {
                    "id": "read",
                    "kind": "tool",
                    "title": "Read it",
                    "tool": "Read",
                    "args": {"path": "{{path}}"},
                    "save_as": "text",
                }
            ],
        },
        "notes": ["The path became an input."],
    }
    read = _tool_call("c1", "Read", {"path": "input.txt"})
    fake_model = FakeToolCallingChatModel(
        responses=[
            AIMessage(content="", tool_calls=[read]),
            AIMessage(content="done"),
            AIMessage(content=json.dumps(draft)),
        ]
    )
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        empty = client.post("/api/threads/t_empty/workflow-draft", json={})
        _run_turn(client, "t_draft", "read input.txt")
        response = client.post("/api/threads/t_draft/workflow-draft", json={"name": ""})

    assert empty.status_code == 400
    assert "hasn't used any tools" in empty.json()["error"]
    assert response.status_code == 200
    body = response.json()
    assert body["name"] == "Read the input"
    assert body["notes"] == ["The path became an input."]
    assert body["workflow"]["steps"][0]["args"] == {"path": "{{path}}"}
    curator_request = str(fake_model.received[-1][-1].content)
    assert '[tool call #1] Read({"path": "input.txt"})' in curator_request
    # Nothing is saved until the person reviews the draft.
    assert ScheduledTriggerStore(tmp_path / "state").list_all() == []


def test_validate_workflow_normalizes_or_explains_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_model = FakeToolCallingChatModel(responses=[AIMessage(content="unused")])
    step = {"id": "a", "kind": "check", "title": "A", "conditions": []}
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        ok = client.post("/api/workflows/validate", json={"workflow": {"steps": []}})
        bad = client.post("/api/workflows/validate", json={"workflow": {"steps": [step]}})

    empty = {
        "version": 1,
        "inputs": [],
        "steps": [],
        "autonomy": None,
        "after_failure": [],
        "memory": [],
    }
    assert ok.json() == {"workflow": empty}
    assert bad.status_code == 400
    assert "step 1" in bad.json()["error"]


def _loop_workflow(skip: str) -> dict[str, Any]:
    return {
        "steps": [
            {"id": "ls", "kind": "tool", "title": "List", "tool": "Glob",
             "args": {"pattern": "*.txt"}, "save_as": "listing"},
            {"id": "each", "kind": "loop", "title": "Each file", "over": "listing.files",
             "item": "file", "collect": "text", "save_as": "texts",
             "steps": [
                 {"id": "read", "kind": "tool", "title": "Read", "tool": "Read",
                  "args": {"path": "{{file}}"}, "save_as": "text"},
                 {"id": "not_b", "kind": "check", "title": "Not B",
                  "conditions": [{"left": {"ref": "file"}, "op": "ne", "right": {"value": skip}}]},
             ]},
            {"id": "keep", "kind": "tool", "title": "Keep", "tool": "Write",
             "args": {"path": "out/all.md", "content": "All: {{texts}}", "overwrite": True}},
        ]
    }  # fmt: skip


def test_a_failed_pass_is_retried_where_it_stopped_not_the_whole_loop_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    for age, name in enumerate(("c", "b", "a")):
        path = workspace / f"{name}.txt"
        path.write_text(f"text {name}", encoding="utf-8")
        # Glob lists newest first; files written in one tick would come in any order.
        os.utime(path, (time.time() - age * 60, time.time() - age * 60))
    fake_model = FakeToolCallingChatModel(responses=[AIMessage(content="unused")])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        created = client.post(
            "/api/scheduled-tasks",
            json={"name": "Each", "kind": "manual", "at": "", "workflow": _loop_workflow("b.txt")},
        ).json()
        trigger_id = created["trigger_id"]
        run = client.post(f"/api/scheduled-tasks/{trigger_id}/run", json={}).json()["run"]
        failed = _wait_for_run_status(client, trigger_id, run["run_id"])

        fixed = {"name": "Each", "kind": "manual", "at": "", "workflow": _loop_workflow("z.txt")}
        assert client.put(f"/api/scheduled-tasks/{trigger_id}", json=fixed).status_code == 200
        client.post(f"/api/scheduled-tasks/{trigger_id}/runs/{run['run_id']}/retry", json={})
        done = _wait_for_run_status(client, trigger_id, run["run_id"])
        activity = client.get(f"/api/threads/{run['thread_id']}/activity").json()

    assert failed["status"] == "failed"
    assert failed["error"] == "Not B: 1 of 1 checks failed"
    stopped = {(s["step_id"], tuple(s["iteration"])): s["status"] for s in failed["steps"]}
    assert stopped[("not_b", (1,))] == "failed" and stopped[("each", ())] == "failed"
    assert done["status"] == "completed", done["error"]
    reads = [s for s in done["steps"] if s["step_id"] == "read"]
    assert [s["iteration"] for s in reads] == [[0], [1], [2]]
    # The first pass wasn't run again.
    first_read = next(s for s in failed["steps"] if s["step_id"] == "read")
    assert reads[0]["finished_at"] == first_read["finished_at"]
    assert (workspace / "out" / "all.md").read_text(encoding="utf-8").count("text") == 3
    assert {t["name"]: t["count"] for t in activity["tools"]} == {
        "Glob": 1, "Read": 3, "Write": 1,
    }  # fmt: skip
    assert [o["path"] for o in activity["outputs"]] == ["out/all.md"]


def test_the_chat_model_drafts_a_fixed_workflow_without_saving_it_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coscribe.tools.bookkeeping.scheduled_tasks import ScheduledTriggerStore

    (tmp_path / "workspace").mkdir()
    (tmp_path / "workspace" / "input.txt").write_text("data", encoding="utf-8")
    draft = {
        "name": "Read the input",
        "workflow": {
            "steps": [{"id": "read", "kind": "tool", "title": "Read it", "tool": "Read",
                       "args": {"path": "input.txt"}, "save_as": "text"}],
        },
        "notes": [],
    }  # fmt: skip
    read = _tool_call("c1", "Read", {"path": "input.txt"})
    fake_model = FakeToolCallingChatModel(
        responses=[
            AIMessage(content="", tool_calls=[read]),
            AIMessage(content="", tool_calls=[_tool_call("c2", "DraftWorkflow", {"name": ""})]),
            AIMessage(content=json.dumps(draft)),
            AIMessage(content="Drafted -- review it on the card."),
        ]
    )
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        with client.websocket_connect("/ws/t_chat_draft") as ws:
            ws.receive_json()  # state
            ws.receive_json()  # history
            ws.send_json({"type": "user_message", "text": "/accept-edits"})
            _receive_until(ws, "state")
            ws.send_json({"type": "user_message", "text": "read input.txt, then make it fixed"})
            streamed = _receive_until(ws, "tasks_changed")
        with client.websocket_connect("/ws/t_chat_draft") as ws:
            ws.receive_json()  # state
            history = ws.receive_json()

    [result] = [e for e in history["entries"] if e.get("tool_name") == "DraftWorkflow"]
    assert result["result"]["status"] == "drafted", result["result"]
    assert result["result"]["workflow"]["steps"][0]["tool"] == "Read"
    assert result["result"]["environment"] == "default"
    # The curator saw the read that worked, not the draft call itself.
    curator_request = str(fake_model.received[2][-1].content)
    assert '[tool call #1] Read({"path": "input.txt"})' in curator_request
    assert "DraftWorkflow(" not in curator_request
    # The curator's own reply isn't the assistant talking.
    chat_text = "".join(
        str(m.get("text", "")) for m in streamed if m["type"] in ("agent_delta", "agent_message")
    )
    assert '"workflow"' not in chat_text
    assert "Drafted -- review it on the card." in chat_text
    assert ScheduledTriggerStore(tmp_path / "state").list_all() == []


def test_a_tasks_runs_work_in_its_environment_until_it_is_deleted_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coscribe.runtime import Environments, NetworkAccess

    folder = tmp_path / "elsewhere"
    folder.mkdir()
    (folder / "only-here.txt").write_text("found me", encoding="utf-8")
    workflow = {
        "steps": [{"id": "read", "kind": "tool", "title": "Read", "tool": "Read",
                   "args": {"path": "only-here.txt"}, "save_as": "text"}],
    }  # fmt: skip
    fake_model = FakeToolCallingChatModel(responses=[AIMessage(content="unused")])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        env_id = client.post(
            "/api/environments",
            json={"name": "Elsewhere", "folders": [str(folder)], "network": {"mode": "none"}},
        ).json()["id"]
        missing = client.post(
            "/api/scheduled-tasks",
            json={"name": "R", "kind": "manual", "at": "", "workflow": workflow,
                  "environment": "env_gone"},
        )  # fmt: skip
        task = client.post(
            "/api/scheduled-tasks",
            json={"name": "R", "kind": "manual", "at": "", "workflow": workflow,
                  "environment": env_id},
        ).json()  # fmt: skip
        run = client.post(f"/api/scheduled-tasks/{task['trigger_id']}/run", json={}).json()["run"]
        done = _wait_for_run_status(client, task["trigger_id"], run["run_id"])
        [listed] = [e for e in client.get("/api/environments").json()["environments"]
                    if e["id"] == env_id]  # fmt: skip
        network = NetworkAccess(tmp_path / "state").get(run["thread_id"])
        client.delete(f"/api/environments/{env_id}")
        [after] = client.get("/api/scheduled-tasks").json()

    assert missing.status_code == 400 and "no environment" in missing.json()["error"]
    assert task["environment"] == env_id and listed["tasks"] == 1
    assert done["status"] == "completed", done.get("error")
    assert done["steps"][0]["output"] == "found me"
    # The run's conversation reaches only what the environment allows.
    assert network["mode"] == "none"
    assert after["environment"] == "default"
    assert Environments(tmp_path / "state").environment_of(run["thread_id"]) == "default"


def _saved_workflow_task(tmp_path: Path) -> Any:
    from coscribe.tools.bookkeeping.scheduled_tasks import ScheduledTriggerStore, create_trigger

    workflow = {
        "steps": [{"id": "read", "kind": "tool", "title": "Read it", "tool": "Read",
                   "args": {"path": "input.txt"}, "save_as": "text"}],
    }  # fmt: skip
    return create_trigger(
        ScheduledTriggerStore(tmp_path / "state"),
        name="Read the input",
        kind="manual",
        at="",
        prompt="",
        workflow=workflow,
    )


def test_revising_a_saved_workflow_proposes_changes_without_saving_them_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coscribe.tools.bookkeeping.scheduled_tasks import ScheduledTriggerStore

    task = _saved_workflow_task(tmp_path)
    revised = {
        "workflow": {
            "steps": [
                {"id": "read", "kind": "tool", "title": "Read it", "tool": "Read",
                 "args": {"path": "input.txt"}, "save_as": "text"},
                {"id": "check", "kind": "check", "title": "Not empty",
                 "conditions": [{"left": {"ref": "text"}, "op": "not_empty"}]},
            ],
        },
        "changes": ["Stops the run when the file is empty"],
        "notes": [],
    }  # fmt: skip
    revise = _tool_call(
        "c1", "ReviseWorkflow", {"task_id": task.trigger_id, "request": "stop if it's empty"}
    )
    fake_model = FakeToolCallingChatModel(
        responses=[
            AIMessage(content="", tool_calls=[revise]),
            AIMessage(content=json.dumps(revised)),
            AIMessage(content="Review the changes on the card."),
        ]
    )
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        with client.websocket_connect("/ws/t_revise") as ws:
            ws.receive_json()  # state
            ws.receive_json()  # history
            ws.send_json({"type": "user_message", "text": "make it stop if the file is empty"})
            messages = _receive_until(ws, "tasks_changed")

    [result] = [m for m in messages if m.get("tool_name") == "ReviseWorkflow" and "result" in m]
    raw = result["result"]
    proposal = json.loads(raw) if isinstance(raw, str) else raw
    assert proposal["status"] == "drafted", proposal
    assert proposal["trigger_id"] == task.trigger_id
    assert proposal["changes"] == ["Stops the run when the file is empty"]
    assert [s["id"] for s in proposal["workflow"]["steps"]] == ["read", "check"]
    reviser_request = str(fake_model.received[1][-1].content)
    assert "stop if it's empty" in reviser_request
    assert '"id": "read"' in reviser_request
    saved = ScheduledTriggerStore(tmp_path / "state").load(task.trigger_id)
    assert saved is not None and len(saved.workflow["steps"]) == 1


def test_a_revised_draft_of_a_saved_workflow_stays_a_change_to_that_task_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import coscribe.conversation.session as session_module

    ids = iter(["d1", "d2"])
    monkeypatch.setattr(session_module, "_new_draft_id", lambda: next(ids))
    task = _saved_workflow_task(tmp_path)

    def proposal(*step_ids: str) -> AIMessage:
        steps = [
            {"id": i, "kind": "tool", "title": i, "tool": "Read", "args": {"path": "in.txt"}}
            for i in step_ids
        ]
        changes = [f"Reads it {len(steps)} times"]
        return AIMessage(
            content=json.dumps({"workflow": {"steps": steps}, "changes": changes, "notes": []})
        )

    fake_model = FakeToolCallingChatModel(
        responses=[
            AIMessage(content="", tool_calls=[_tool_call(
                "c1", "ReviseWorkflow", {"task_id": task.trigger_id, "request": "read it twice"}
            )]),
            proposal("read", "again"),
            AIMessage(content="", tool_calls=[_tool_call(
                "c2", "ReviseWorkflow", {"draft_id": "d1", "request": "and a third time"}
            )]),
            proposal("read", "again", "third"),
            AIMessage(content="Review the changes on the card."),
        ]
    )  # fmt: skip
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        with client.websocket_connect("/ws/t_revise_twice") as ws:
            ws.receive_json()  # state
            ws.receive_json()  # history
            ws.send_json({"type": "user_message", "text": "read the file twice, then three times"})
            messages = _receive_until(ws, "tasks_changed")

    results = [
        m["result"] for m in messages if m.get("tool_name") == "ReviseWorkflow" and "result" in m
    ]
    second = json.loads(results[-1]) if isinstance(results[-1], str) else results[-1]
    assert second["draft_id"] == "d2", second
    assert second["trigger_id"] == task.trigger_id
    assert [s["id"] for s in second["workflow"]["steps"]] == ["read", "again", "third"]


class _FakeCheckpointer:
    def __init__(self, thread_ids: list[str]) -> None:
        self.thread_ids = thread_ids
        self.conn = self

    async def setup(self) -> None:
        return None

    async def execute(self, *args: Any) -> "_FakeCheckpointer":
        return self

    async def fetchall(self) -> list[tuple[str]]:
        return [(thread_id,) for thread_id in self.thread_ids]


def _scheduler(tmp_path: Path, **overrides: Any) -> tuple[Any, Any, list[str]]:
    from coscribe.web.background_events import BackgroundEventBus
    from coscribe.web.scheduler import Scheduler

    deleted: list[str] = []

    async def _delete(thread_id: str) -> bool:
        deleted.append(thread_id)
        return True

    async def _no_wakes(*args: Any, **kwargs: Any) -> list[Any]:
        return []

    values: dict[str, Any] = {
        "sessions": {},
        "get_session_async": None,
        "delete_thread_data": _delete,
        "checkpointer": lambda: _FakeCheckpointer([]),
        "poll_due_wakes": _no_wakes,
        "poll_due_scheduled_tasks": _no_wakes,
    }
    values.update(overrides)
    bus = BackgroundEventBus()
    scheduler = Scheduler(
        _settings(tmp_path, wake_poll_seconds=0),
        values["sessions"],
        bus,
        values["get_session_async"],
        values["delete_thread_data"],
        values["checkpointer"],
        values["poll_due_wakes"],
        values["poll_due_scheduled_tasks"],
    )
    return scheduler, bus, deleted


def test_scheduler_sweeps_run_conversations_that_no_task_lists(tmp_path: Path) -> None:
    import asyncio

    from coscribe.tools.bookkeeping.scheduled_tasks import (
        ScheduledRun,
        ScheduledTriggerStore,
        create_trigger,
        run_thread_id,
    )

    settings = _settings(tmp_path)
    store = ScheduledTriggerStore(settings.state_dir)
    task = create_trigger(store, name="t", kind="manual", at="", prompt="p")
    kept = run_thread_id(task.trigger_id, "r1")
    task.runs.append(ScheduledRun(run_id="r1", thread_id=kept, started_at="x", source="manual"))
    store.save(task)
    called = f"{kept}~run-task~pass"
    lane = f"{kept}~parallel~pass~0"
    nested = f"{lane}~run-task~pass"
    orphan = run_thread_id(task.trigger_id, "r10")
    orphan_lane = f"{orphan}~parallel~pass~1"
    threads = [kept, called, lane, nested, orphan, orphan_lane]
    scheduler, _, deleted = _scheduler(tmp_path, checkpointer=lambda: _FakeCheckpointer(threads))

    assert asyncio.run(scheduler.sweep_orphaned_run_threads()) == 2
    assert deleted == [orphan, orphan_lane]


def test_scheduler_announces_how_a_finished_run_ended(tmp_path: Path) -> None:
    import asyncio

    from coscribe.tools.bookkeeping.scheduled_tasks import (
        ScheduledRun,
        ScheduledTriggerStore,
        create_trigger,
    )

    store = ScheduledTriggerStore(_settings(tmp_path).state_dir)
    task = create_trigger(store, name="Daily digest", kind="manual", at="", prompt="p")
    run = ScheduledRun(
        run_id="r1", thread_id="t", started_at="x", source="manual", status="completed"
    )
    task.runs.append(run)
    store.save(task)
    scheduler, bus, _ = _scheduler(tmp_path)
    queue = bus.subscribe()

    asyncio.run(scheduler.announce_run("no-such-task", run))
    asyncio.run(scheduler.announce_run(task.trigger_id, None))
    assert queue.empty()
    asyncio.run(scheduler.announce_run(task.trigger_id, run))

    event = queue.get_nowait()
    assert (event["kind"], event["status"], event["title"]) == (
        "scheduled_task",
        "completed",
        "Daily digest",
    )


def test_scheduler_fires_due_wakes_and_nudges_the_open_tab(tmp_path: Path) -> None:
    import asyncio

    from coscribe.tools.bookkeeping.selfwake import WakeRequest

    class _Tab:
        resynced = 0

        async def notify_resync(self) -> None:
            self.resynced += 1

    tab = _Tab()
    calls = {"wakes": 0, "tasks": 0}

    async def _wakes(*args: Any, **kwargs: Any) -> list[Any]:
        calls["wakes"] += 1
        if calls["wakes"] > 1:
            return []
        return [
            WakeRequest(wake_id="w", thread_id="open", kind="timer", reason="r", created_at="x")
        ]

    async def _tasks(*args: Any, **kwargs: Any) -> list[Any]:
        calls["tasks"] += 1
        return []

    scheduler, bus, _ = _scheduler(
        tmp_path,
        sessions={"open": tab},
        poll_due_wakes=_wakes,
        poll_due_scheduled_tasks=_tasks,
    )
    queue = bus.subscribe()

    async def _run() -> None:
        await scheduler.start()
        for _ in range(100):
            if tab.resynced and calls["tasks"]:
                break
            await asyncio.sleep(0.01)
        await scheduler.stop()

    asyncio.run(_run())

    assert calls["wakes"] >= 1, "the wake loop never ran within the wait"
    assert tab.resynced == 1
    assert queue.get_nowait()["kind"] == "wake"
    assert calls["tasks"] >= 1


def test_scheduler_stop_cancels_runs_still_in_flight(tmp_path: Path) -> None:
    import asyncio

    scheduler, _, _ = _scheduler(tmp_path)

    async def _run() -> asyncio.Task[None]:
        task = asyncio.create_task(asyncio.sleep(60))
        scheduler.track_background(task)
        await scheduler.start()
        await scheduler.stop()
        return task

    task = asyncio.run(_run())

    assert task.cancelled()


@pytest.mark.parametrize(
    ("executor", "typed"), [("python", True), ("python", False), ("default", False)]
)
def test_scheduled_python_read_step(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, executor: str, typed: bool
) -> None:
    root = tmp_path / "workspace"
    root.mkdir()
    (root / "notes.txt").write_text("one two three", encoding="utf-8")
    read = _tool_call("read", "Read", {"path": "notes.txt"})
    model = FakeToolCallingChatModel(
        responses=[
            AIMessage(content="", tool_calls=[read]),
            AIMessage(content='{"outcome":"done","words":3}' if typed else "Three words."),
        ]
    )
    options = {"workflow_agent_executor": "python"} if executor == "python" else {}
    with _client_lg(tmp_path, monkeypatch, model, **options) as client:
        created = client.post(
            "/api/scheduled-tasks",
            json={
                "name": "Count words",
                "kind": "manual",
                "at": "",
                "workflow": {
                    "version": 2,
                    "steps": [
                        {
                            "id": "count",
                            "kind": "agent",
                            "title": "Count words",
                            "goal": "Count the words in notes.txt",
                            "tools": ["Read"],
                            "fields": [{"name": "words", "type": "number"}] if typed else [],
                            "save_as": "counted",
                        }
                    ],
                },
            },
        )
        key = created.json()["trigger_id"]
        run = client.post(f"/api/scheduled-tasks/{key}/run", json={}).json()["run"]
        result = _wait_for_run_status(client, key, run["run_id"])
        assert result["status"] == "completed", result
        assert "one two three" in str(model.received[1][-1].content)
        assert bool(list((tmp_path / "state/workflow_agents").glob("*.python.json"))) == (
            executor == "python"
        )


def test_scheduled_retry_and_approval_across_two_restarts(tmp_path, monkeypatch):
    (tmp_path / "workspace").mkdir()
    (tmp_path / "workspace" / "notes.txt").write_text("one two", encoding="utf-8")
    model = FakeToolCallingChatModel(
        responses=[_structured({"words": 0}), _structured({"words": 2})]
    )
    with _client_lg(tmp_path, monkeypatch, model) as client:
        tid = _create_workflow_task(client)["trigger_id"]
        task_url = f"/api/scheduled-tasks/{tid}"
        rid = client.post(f"{task_url}/run", json={}).json()["run"]["run_id"]
        assert _wait_for_run_status(client, tid, rid)["status"] == "failed"
    assert (tmp_path / "state" / "chats" / "runtime_lg_checkpoints.sqlite").is_file()
    assert not (tmp_path / "state" / "runtime_lg_checkpoints.sqlite").exists()
    url = f"{task_url}/runs/{rid}"
    with _client_lg(tmp_path, monkeypatch, model) as client:
        assert client.post(f"{url}/retry", json={"step_id": "count"}).status_code == 200
        assert _wait_for_run_status(client, tid, rid)["status"] == "needs_approval"
    with _client_lg(tmp_path, monkeypatch, model) as client:
        assert client.post(f"{url}/answer", json={"approved": True}).status_code == 200
        assert _wait_for_run_status(client, tid, rid)["status"] == "completed"
        assert client.post(f"{url}/answer", json={"approved": True}).status_code == 409
    assert (tmp_path / "workspace" / "out.md").read_text(encoding="utf-8") == "2 words"


def test_task_browser_viewport_round_trip(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    task = {"name": "Report", "kind": "daily", "at": "09:00", "prompt": "Read the report"}
    proposed = {"width": 1440, "height": 900}
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        path = "/api/scheduled-tasks"
        fresh = client.post(path, json=task).json()
        assert fresh["browser_viewport"] == {"width": 1280, "height": 768}
        legacy = client.post(path, json={**task, "browser_viewport": None}).json()
        url = path + "/" + legacy["trigger_id"]
        assert "browser_viewport" not in client.put(url, json=task).json()
        assert "browser_viewport" not in client.patch(url, json={"name": "Existing task"}).json()
        configured = client.patch(url, json={"browser_viewport": proposed}).json()
        assert configured["browser_viewport"] == proposed
        assert client.put(url, json=task).json()["browser_viewport"] == proposed
        assert client.patch(url, json={"browser_viewport": {"width": 320}}).status_code == 400
        assert client.patch(url, json={"name": "Revised"}).json()["browser_viewport"] == proposed
        assert "browser_viewport" not in client.patch(url, json={"browser_viewport": None}).json()

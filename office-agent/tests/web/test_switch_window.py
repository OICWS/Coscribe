"""Model switches use only scripted replies and temporary chat checkpoints."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from langchain_core.messages import AIMessage

from coscribe.conversation import ThreadModelStore
from coscribe.runtime_lg.scheduled_tasks import _run_in_session

from .helpers import FakeToolCallingChatModel, _client_lg, _FakeContextWindowClient, _receive_until
from .test_chat_compaction import _open, _Script, _stored, _turn


@pytest.mark.parametrize(("text", "window"), [("字" * 96000, 32000), ("x" * 49000, 15000)])
def test_window_counts_visible_history_and_compaction_trigger(tmp_path, monkeypatch, text, window):
    model = _Script(responses=[])
    monkeypatch.setattr(
        _FakeContextWindowClient,
        "get_context_window",
        lambda self, name: window if name == "fake:small" else 128000,
    )
    with _client_lg(tmp_path, monkeypatch, model) as client:
        with client.websocket_connect("/ws/memo?identity=1") as ws:
            _open(ws)
            _turn(ws, text)
            before = client.portal.call(_stored, tmp_path / "state")
            ws.send_json({"type": "switch_model", "model": "fake:small"})
            result = ws.receive_json()
            assert result["type"] == "error" and "larger" in result["message"]
            assert len(model.received) == 1
            assert client.portal.call(_stored, tmp_path / "state") == before


def test_disabled_saved_model_returns_the_unsent_message(tmp_path, monkeypatch):
    model = _Script(responses=[])
    state = tmp_path / "state"
    with _client_lg(tmp_path, monkeypatch, model) as client:
        with client.websocket_connect("/ws/memo?identity=1") as ws:
            _open(ws)
            _turn(ws, "x" * 48000)
            before = client.portal.call(_stored, state)
    store = ThreadModelStore(state)
    store.set("memo", "fake:disabled", "medium")
    monkeypatch.setattr(_FakeContextWindowClient, "get_context_window", lambda *_: 8000)
    small = _Script(responses=[])
    with _client_lg(tmp_path, monkeypatch, small) as client:
        with client.websocket_connect("/ws/memo?identity=1") as ws:
            name, entries = _open(ws)
            assert name == "fake:model" and entries and not small.received
            ws.send_json({"type": "user_message", "text": "new question", "request_id": "draft"})
            result = ws.receive_json()
            assert result["type"] == "error" and "larger" in result["message"]
            assert result["unsent_request_id"] == "draft"
            assert result["reply_failure"] == "fallback_window"
            assert not small.received
            assert client.portal.call(_stored, state) == before
            assert store.get("memo") == ("fake:disabled", "medium")


async def test_failed_scheduled_switch_never_sends_the_prompt():
    async def reject(name, socket):
        await socket.send_json({"type": "error", "message": "unavailable"})

    session = SimpleNamespace(
        _model_string="fake:default", switch_model=reject, handle_user_message=AsyncMock()
    )
    trigger = SimpleNamespace(
        model="fake:other",
        name="example",
        prompt="draft",
        approval_mode="manual",
        notes_enabled=False,
    )
    run = SimpleNamespace(source="manual", started_at="2026-12-31T00:00:00")
    result = await _run_in_session(trigger, run, "", session)
    assert result == ("failed", "unavailable")
    session.handle_user_message.assert_not_awaited()


async def test_failed_investigation_switch_never_sends_content(tmp_path, monkeypatch):
    from coscribe.runtime_lg import scheduled_tasks as tasks

    async def reject(name, socket):
        await socket.send_json({"type": "error", "message": "unavailable"})

    session = SimpleNamespace(
        _model_string="fake:default", switch_model=reject, handle_user_message=AsyncMock()
    )
    run = SimpleNamespace(status="failed", steps=[])
    trigger = SimpleNamespace(
        find_run=lambda _: run, source_thread=None, workflow=None, name="example"
    )
    store = SimpleNamespace(load=lambda _: trigger, record_evidence=lambda *a, **kw: None)
    monkeypatch.setattr(tasks, "ScheduledTriggerStore", lambda _: store)
    monkeypatch.setattr(tasks, "build_investigation_prompt", lambda *_: "diagnose")
    monkeypatch.setattr(tasks, "heals_to_revise", lambda *_: [])
    with pytest.raises(RuntimeError, match="unavailable"):
        await tasks.start_investigation(
            tmp_path,
            "t",
            "run",
            "thread",
            "fake:other",
            AsyncMock(return_value=session),
            attended=False,
        )
    session.handle_user_message.assert_not_awaited()


@pytest.mark.parametrize("target", [64000, 1000000, 2000000])
async def test_last_reported_input_controls_even_an_upsize(tmp_path, monkeypatch, target):
    from ..test_prompt_cache import _RecordingModel, _session, _Socket

    model = _RecordingModel(responses=[])
    session = _session(tmp_path, monkeypatch, model, "memo", tmp_path / "folder")
    monkeypatch.setattr(session._context_window_client, "get_context_window", lambda _: target)
    session._last_usage_metadata = {
        "input_tokens": int(target * 0.8),
        "output_tokens": 0,
        "total_tokens": int(target * 0.8),
    }
    sink = AsyncMock()
    await session.switch_model("fake:other", sink)
    assert sink.send_json.await_args.args[0]["type"] == "error"
    assert session.model_string == "fake:model" and not model.received
    await session.switch_model("fake:model", _Socket(), "medium")
    assert ThreadModelStore(tmp_path / "state").get("memo") == ("fake:model", "medium")


async def test_active_turn_cannot_switch_to_a_smaller_window(tmp_path, monkeypatch):
    from ..test_prompt_cache import _RecordingModel, _session

    model = _RecordingModel(responses=[])
    session = _session(tmp_path, monkeypatch, model, "memo", tmp_path / "folder")
    session.turn_running = True
    monkeypatch.setattr(session._context_window_client, "get_context_window", lambda _: 32000)
    sink = AsyncMock()
    await session.switch_model("fake:other", sink)
    assert "finish" in sink.send_json.await_args.args[0]["message"]
    assert sink.send_json.await_args.args[0]["reply_failure"] == "switch_during_reply"
    assert session.model_string == "fake:model" and not model.received
    monkeypatch.setattr(session._context_window_client, "get_context_window", lambda _: 1000000)
    await session.switch_model("fake:larger", sink)
    assert session.model_string == "fake:larger" and not model.received


async def test_failed_workflow_resolution_cannot_use_default(tmp_path):
    from langgraph.checkpoint.memory import InMemorySaver

    from ..test_workflow_engine import Harness

    harness = Harness(tmp_path, [])

    def unavailable(name):
        raise ValueError("model unavailable")

    harness.ctx.make_model = unavailable
    outcome = await harness.run(InMemorySaver()).start({})
    assert outcome.status == "failed" and outcome.step_id == "summarize"
    assert not harness.model.received


@pytest.mark.parametrize("kept_input", [100, 51200])
def test_rewind_uses_only_retained_input_usage(tmp_path, monkeypatch, kept_input):
    def answer(tokens):
        return AIMessage(
            content="Ready.",
            usage_metadata={"input_tokens": tokens, "output_tokens": 1, "total_tokens": tokens + 1},
        )

    model = FakeToolCallingChatModel(responses=[answer(kept_input), answer(60000)])
    monkeypatch.setattr(
        _FakeContextWindowClient,
        "get_context_window",
        lambda self, name: 64000 if name == "fake:small" else 128000,
    )
    with _client_lg(tmp_path, monkeypatch, model) as client:
        with client.websocket_connect("/ws/memo?identity=1") as ws:
            _open(ws)
            _turn(ws, "Keep this.")
            ws.send_json({"type": "user_message", "text": "Discard this.", "request_id": "later"})
            [saved] = [
                e for e in _receive_until(ws, "tasks_changed") if e["type"] == "message_saved"
            ]
            ws.send_json(
                {
                    "type": "rewind_message",
                    "view_id": saved["view_id"],
                    "message_id": saved["message_id"],
                }
            )
            assert ws.receive_json()["type"] == "rewound"
            before = client.portal.call(_stored, tmp_path / "state")
            ws.send_json({"type": "switch_model", "model": "fake:small"})
            event = ws.receive_json()
            if kept_input == 100:
                assert event["type"] == "state" and event["model"] == "fake:small"
            else:
                assert event["type"] == "error" and "larger" in event["message"]
            assert client.portal.call(_stored, tmp_path / "state") == before
            assert len(model.received) == 2

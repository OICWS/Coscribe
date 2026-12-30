from __future__ import annotations

import asyncio
import json
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest
from langchain_core.exceptions import IncompleteStreamError
from langchain_core.messages import AIMessageChunk, ToolMessage
from langchain_core.outputs import ChatGenerationChunk

from .helpers import FakeToolCallingChatModel, _client_lg, _receive_until


def _chunk(text: str) -> ChatGenerationChunk:
    return ChatGenerationChunk(message=AIMessageChunk(content=text))


def test_rejoin_during_a_model_retry_preserves_one_saved_request(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    second, release = threading.Event(), asyncio.Event()

    class Model(FakeToolCallingChatModel):
        async def _astream(self, messages, *args, **kwargs):
            self.received.append(list(messages))
            if len(self.received) == 1:
                yield _chunk("discarded partial")
                raise IncompleteStreamError()
            second.set()
            await asyncio.wait_for(release.wait(), 10)
            yield _chunk("complete replacement")

    model = Model(responses=[])
    with _client_lg(tmp_path, monkeypatch, model) as client:
        url = "/ws/model-retry-rejoin?identity=1&pages=1"
        try:
            with client.websocket_connect(url) as old:
                _receive_until(old, "history")
                old.send_json({"type": "user_message", "text": "Keep this", "request_id": "one"})
                first = _receive_until(old, "agent_delta")[-1]
                reset = _receive_until(old, "agent_delta")[-1]
                assert first["text"] == "discarded partial" and first["attempt_id"]
                assert reset["text"] == "" and reset["reset"] is True
                assert reset["attempt_id"] == first["attempt_id"]
                assert second.wait(10)
            with client.websocket_connect(url) as current:
                initial = _receive_until(current, "history")[-1]
                assert "one" in initial["pending_requests"]
                current.send_json(
                    {"type": "user_message", "text": "Keep this", "request_id": "one"}
                )
                repeated = _receive_until(current, "history")[-1]
                assert "one" in repeated["pending_requests"]
                assert len(model.received) == 2
                client.portal.call(release.set)
                delivered = _receive_until(current, "tasks_changed")
                assert not any(e["type"] == "agent_message" for e in delivered)
                final = [e for e in delivered if e["type"] == "history"][-1]
                assert final["saved_requests"] == ["one"]
                assert [e["text"] for e in final["entries"] if e["kind"] == "user"] == ["Keep this"]
                assert [e["text"] for e in final["entries"] if e["kind"] == "agent"] == [
                    "complete replacement"
                ]
                assert len(model.received) == 2
        finally:
            client.portal.call(release.set)


def test_model_retry_exhaustion_is_a_visible_error_not_a_finished_reply(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class Model(FakeToolCallingChatModel):
        async def _astream(self, messages, *args, **kwargs):
            self.received.append(list(messages))
            yield _chunk("discarded unfinished text")
            raise IncompleteStreamError()

    model = Model(responses=[])
    with _client_lg(tmp_path, monkeypatch, model) as client:
        url = "/ws/model-retry-exhausted?identity=1&pages=1"
        with client.websocket_connect(url) as ws:
            _receive_until(ws, "history")
            ws.send_json({"type": "user_message", "text": "Keep this", "request_id": "one"})
            events = _receive_until(ws, "error")
            error = events[-1]
            assert error["reply_failure"] == "interrupted"
            assert "one retry" in error["message"]
            assert not any(e["type"] == "agent_message" for e in events)
            deltas = [e for e in events if e["type"] == "agent_delta"]
            assert [e["text"] for e in deltas] == [
                "discarded unfinished text",
                "",
                "discarded unfinished text",
                "",
            ]
            assert deltas[1]["reset"] and deltas[3]["reset"]
            assert deltas[0]["attempt_id"] == deltas[1]["attempt_id"]
            assert deltas[2]["attempt_id"] == deltas[3]["attempt_id"]
            assert deltas[0]["attempt_id"] != deltas[2]["attempt_id"]
        with client.websocket_connect(url) as ws:
            history = _receive_until(ws, "history")[-1]
            assert [e["text"] for e in history["entries"] if e["kind"] == "user"] == ["Keep this"]
            assert not [e for e in history["entries"] if e["kind"] == "agent"]
            assert history["saved_requests"] == ["one"]
            assert len(model.received) == 2


def test_stop_during_library_retry_backoff_does_not_start_a_second_model_call(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from langchain.agents.middleware import model_retry

    waiting, release = threading.Event(), asyncio.Event()
    original_sleep = asyncio.sleep

    async def held_sleep(delay: float) -> None:
        waiting.set()
        await asyncio.wait_for(release.wait(), 10)
        await original_sleep(delay)

    # Synchronize only the retry library's actual delay await in this test.
    # Leave every production timeout and the original delay value untouched.
    monkeypatch.setattr(model_retry, "asyncio", SimpleNamespace(sleep=held_sleep))

    class Model(FakeToolCallingChatModel):
        async def _astream(self, messages, *args, **kwargs):
            self.received.append(list(messages))
            yield _chunk("cut")
            raise IncompleteStreamError()

    model = Model(responses=[])
    with _client_lg(tmp_path, monkeypatch, model) as client:
        try:
            with client.websocket_connect("/ws/model-retry-stop?identity=1") as ws:
                _receive_until(ws, "history")
                ws.send_json({"type": "user_message", "text": "Stop this", "request_id": "one"})
                _receive_until(ws, "agent_delta")
                reset = _receive_until(ws, "agent_delta")[-1]
                assert reset["reset"] is True
                assert waiting.wait(10)
                ws.send_json({"type": "stop"})
                events = _receive_until(ws, "tasks_changed")
                assert not any(e["type"] == "error" for e in events)
                assert any(
                    e.get("stopped_request_id") == "one"
                    or (e["type"] == "message_saved" and e.get("request_id") == "one")
                    for e in events
                )
                assert len(model.received) == 1
        finally:
            client.portal.call(release.set)


def test_a_cut_file_tool_draft_is_closed_without_a_write_or_approval(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "workspace"
    root.mkdir()
    fixture = root / "report.md"
    original = b"one\ntwo\nthree\nfour\nfive\n"
    fixture.write_bytes(original)

    class Model(FakeToolCallingChatModel):
        async def _astream(self, messages, *args, **kwargs):
            self.received.append(list(messages))
            if len(self.received) == 1:
                # Arguments parse as a preview, but no terminal model reply exists.
                raw = json.dumps(
                    {"path": "report.md", "content": "---\ncoscribe: doc\n---\n\none\ntwo\nthree"}
                )[:-1]
                yield ChatGenerationChunk(
                    message=AIMessageChunk(
                        content="",
                        tool_call_chunks=[
                            {
                                "type": "tool_call_chunk",
                                "name": "Write",
                                "args": raw,
                                "id": "draft-cut",
                                "index": 0,
                            }
                        ],
                    )
                )
                raise IncompleteStreamError()
            yield _chunk("No unfinished write was applied.")

    model = Model(responses=[])
    with _client_lg(tmp_path, monkeypatch, model) as client:
        with client.websocket_connect("/ws/model-retry-draft?identity=1") as ws:
            _receive_until(ws, "history")
            ws.send_json({"type": "user_message", "text": "Update report", "request_id": "one"})
            events = _receive_until(ws, "tasks_changed")
            [preview] = [e for e in events if e["type"] == "doc_draft"]
            [closed] = [e for e in events if e["type"] == "doc_draft_finished"]
            assert closed["id"] == preview["id"] and closed["committed"] is False
            assert not any(
                e["type"] in ("approval_required", "tool_started", "tool_result") for e in events
            )
            assert fixture.read_bytes() == original
            assert [e["text"] for e in events if e["type"] == "agent_message"] == [
                "No unfinished write was applied."
            ]
            assert len(model.received) == 2


def test_cut_after_durable_tool_result_does_not_execute_the_tool_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "workspace"
    root.mkdir()
    (root / "fixture.txt").write_bytes(b"synthetic data")

    class Model(FakeToolCallingChatModel):
        async def _astream(self, messages, *args, **kwargs):
            self.received.append(list(messages))
            number = len(self.received)
            if number == 1:
                yield ChatGenerationChunk(
                    message=AIMessageChunk(
                        content="",
                        tool_call_chunks=[
                            {
                                "type": "tool_call_chunk",
                                "name": "Read",
                                "args": json.dumps({"path": "fixture.txt"}),
                                "id": "read-one",
                                "index": 0,
                            }
                        ],
                    )
                )
            else:
                results = [m for m in messages if isinstance(m, ToolMessage)]
                assert len(results) == 1 and "synthetic data" in str(results[0].content)
                if number == 2:
                    yield _chunk("discarded after tool")
                    raise IncompleteStreamError()
                yield _chunk("Read completed once.")

    model = Model(responses=[])
    with _client_lg(tmp_path, monkeypatch, model) as client:
        with client.websocket_connect("/ws/model-retry-tool?identity=1") as ws:
            _receive_until(ws, "history")
            ws.send_json({"type": "user_message", "text": "Read fixture", "request_id": "one"})
            events = _receive_until(ws, "tasks_changed")
            results = [e for e in events if e["type"] == "tool_result"]
            assert len(results) == 1 and results[0]["tool_name"] == "Read"
            assert [e["text"] for e in events if e["type"] == "agent_message"] == [
                "Read completed once."
            ]
            assert len(model.received) == 3
            assert (root / "fixture.txt").read_bytes() == b"synthetic data"


def test_receipt_failure_after_actual_approved_write_explains_uncertain_outcome(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import sqlite3
    from contextlib import closing

    from langchain_core.messages import AIMessage

    from coscribe.runtime.effects import Effect

    from .helpers import _tool_call

    root = tmp_path / "workspace"
    root.mkdir()
    path = root / "uncertain.txt"
    completion_attempts: list[str] = []

    def lose_result(self, result):
        # Fault only the durable result receipt, *after* the actual authorized
        # synthetic file operation ran. Never fault the approval or private data.
        completion_attempts.append(self.key)
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(Effect, "complete", lose_result)
    call = _tool_call("one-write", "Write", {"path": "uncertain.txt", "content": "synthetic write"})
    model = FakeToolCallingChatModel(
        responses=[
            AIMessage("", tool_calls=[call]),
            AIMessage("unexpected later model call"),
        ]
    )
    with _client_lg(tmp_path, monkeypatch, model) as client:
        with client.websocket_connect("/ws/uncertain-result?identity=1&pages=1") as ws:
            _receive_until(ws, "history")
            ws.send_json(
                {"type": "user_message", "text": "Write the synthetic file", "request_id": "one"}
            )
            approval = _receive_until(ws, "approval_required")[-1]
            assert not path.exists()
            ws.send_json({"type": "approval_response", "id": approval["id"], "approved": True})
            events = _receive_until(ws, "error")
            assert path.read_bytes() == b"synthetic write"
            assert len(completion_attempts) == 1
            assert len(model.received) == 1
            assert not any(e["type"] == "agent_message" for e in events)
            assert not any(e["type"] == "tool_result" and not e["is_error"] for e in events)
            with closing(sqlite3.connect(tmp_path / "state" / "effects.sqlite")) as db:
                assert db.execute("SELECT result FROM effects").fetchall() == [(None,)]
            # A raw storage error is insufficient after an authorized effect
            # may have happened; the person needs to verify before retrying.
            message = events[-1]["message"].lower()
            assert (
                "may already have happened" in message or "may have completed" in message
            ) and "verify" in message, message
            assert events[-1]["reply_failure"] == "effect_uncertain"
            assert "database is locked" not in events[-1]["message"].lower()

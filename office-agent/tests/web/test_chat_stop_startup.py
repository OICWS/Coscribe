# ruff: noqa: E402
"""Stop across the boundary between prompt preparation and the model stream."""

import asyncio
import threading
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("langgraph")

from langchain_core.messages import AIMessageChunk
from langchain_core.outputs import ChatGenerationChunk
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

from coscribe.conversation import ChatSessionLG, stopped_turn
from coscribe.runtime_lg import CheckpointConversations

from .helpers import FakeToolCallingChatModel, _client_lg, _receive_until


def _through_barrier(ws: Any) -> list[dict[str, Any]]:
    ws.send_json({"type": "load_older_messages"})
    return _receive_until(ws, "older_messages")[:-1]


@pytest.mark.parametrize("phase,repeat", [("startup", False), ("stream", False), ("startup", True)])
def test_first_stop_ends_only_its_own_turn(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, phase: str, repeat: bool
) -> None:
    entered = threading.Event()
    cancelled = threading.Event()
    finished = threading.Event()
    next_entered = threading.Event()
    next_finished = threading.Event()
    release_next = asyncio.Event()
    release_cancel = asyncio.Event()
    interrupts = []
    turns = []

    async def hold() -> None:
        entered.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            cancelled.set()
            if repeat:
                await release_cancel.wait()
            raise

    class GatedModel(FakeToolCallingChatModel):
        async def _astream(self, *args: Any, **kwargs: Any) -> Any:
            if not next_entered.is_set():
                assert phase == "stream"
                await hold()
            yield ChatGenerationChunk(message=AIMessageChunk(content="Second reply"))

    async def hook(session: ChatSessionLG, event: str, payload: dict[str, Any]) -> None:
        if event == "Interrupt":
            interrupts.append(event)
        if event != "UserPromptSubmit":
            return
        task = asyncio.current_task()
        assert task is not None and task is session._current_turn_task
        assert session._turn_lock.locked()
        turns.append((session, task))
        if len(turns) == 1:
            task.add_done_callback(lambda _: finished.set())
            if phase == "startup":
                await hold()
        else:
            task.add_done_callback(lambda _: next_finished.set())
            next_entered.set()
            await release_next.wait()

    monkeypatch.setattr(ChatSessionLG, "_run_observational_hooks", hook)
    monkeypatch.setattr(
        CheckpointConversations, "open", lambda _: AsyncSqliteSaver.from_conn_string(":memory:")
    )
    if repeat:
        monkeypatch.setattr(stopped_turn, "still_running", lambda *_: ["independent job"])
    with _client_lg(tmp_path, monkeypatch, GatedModel(responses=[])) as client:
        with client.websocket_connect("/ws/stop-startup") as ws:
            _receive_until(ws, "history")
            ws.send_json({"type": "user_message", "text": "First prompt"})
            assert entered.wait(timeout=10)
            ws.send_json({"type": "stop"})
            if repeat:
                assert cancelled.wait(timeout=10)
                ws.send_json({"type": "stop"})
                assert _through_barrier(ws) == []
                client.portal.call(release_cancel.set)
            assert finished.wait(timeout=10) and cancelled.is_set()
            session, task = turns[0]
            assert task.done() and not session._turn_lock.locked()
            events = _through_barrier(ws)
            assert [e["type"] for e in events] == ["agent_message", "tasks_changed"]
            if repeat:
                assert events[0]["text"].startswith(
                    "[stopped]\n\n(1 background task(s) still running"
                )
                assert interrupts == ["Interrupt", "Interrupt"]
                # A further idle Stop resynchronizes state without replaying the turn.
                ws.send_json({"type": "stop"})
                [idle] = _through_barrier(ws)
                assert idle["type"] == "state" and idle["turn_in_flight"] is False
            else:
                assert events[0]["text"] == "[stopped]"
                assert interrupts == ["Interrupt"]

            ws.send_json({"type": "user_message", "text": "Second prompt"})
            assert next_entered.wait(timeout=10)
            assert _through_barrier(ws) == []
            client.portal.call(release_next.set)
            assert next_finished.wait(timeout=10)
            assert not session._turn_lock.locked()
            reply = _through_barrier(ws)
            assert [e["text"] for e in reply if e["type"] == "agent_message"] == ["Second reply"]
            assert [e["type"] for e in reply if e["type"] != "agent_delta"] == [
                "agent_message",
                "tasks_changed",
            ]

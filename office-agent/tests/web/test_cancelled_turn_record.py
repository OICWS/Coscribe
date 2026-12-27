"""Turn records at the chat socket, including requests that never produce a model update."""

import asyncio
import json
import threading
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
from langchain_core.messages import AIMessage, AIMessageChunk
from langchain_core.outputs import ChatGenerationChunk

from coscribe.conversation.turn_record import turns_path

from .helpers import (
    FakeToolCallingChatModel,
    HangingChatModel,
    _client_lg,
    _receive_until,
    _tool_call,
)

_FIELDS = ("input_tokens", "cached_tokens", "output_tokens")
_FIRST = {
    "input_tokens": 11,
    "output_tokens": 4,
    "total_tokens": 15,
    "input_token_details": {"cache_read": 3},
}
_SECOND = {
    "input_tokens": 17,
    "output_tokens": 2,
    "total_tokens": 19,
    "input_token_details": {"cache_read": 0},
}


class _Requests(HangingChatModel):
    case: str
    starts: int = 0
    cancelled: int = 0

    async def _astream(self, *args: Any, **kwargs: Any) -> AsyncIterator[ChatGenerationChunk]:
        self.starts += 1
        if self.starts == 1:
            if self.case.startswith("retry-"):
                raise RuntimeError("received metadata size exceeds soft limit")
            if self.case.startswith("tool-"):
                yield ChatGenerationChunk(
                    message=AIMessageChunk(
                        content="",
                        usage_metadata=_FIRST,
                        tool_calls=[_tool_call("c1", "Read", {"path": "receipt.txt"})],
                    )
                )
                return
        if self.case.endswith("stop"):
            try:
                self.started.set()
                if self.case == "tool-stop":
                    yield ChatGenerationChunk(message=AIMessageChunk(content="fragment"))
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                self.cancelled += 1
                raise
        if self.case.endswith("broken"):
            yield ChatGenerationChunk(message=AIMessageChunk(content="fragment"))
            raise ConnectionError("synthetic break")
        usage = None if self.case == "tool-missing" else _SECOND
        yield ChatGenerationChunk(message=AIMessageChunk(content="answer", usage_metadata=usage))


async def _settle() -> None:
    # The socket can deliver the reply before the turn writes its line. A new app
    # must also wait for the old saver's background prune before opening the same file.
    for name in ("ChatSessionLG.handle_user_message", "CheckpointUpkeep._prune"):
        for task in tuple(asyncio.all_tasks()):
            if getattr(task.get_coro(), "__qualname__", "") == name:
                await asyncio.shield(task)


@pytest.mark.parametrize(
    ("case", "starts", "outcome"),
    [
        ("stop", 1, "stopped"),
        ("broken", 1, "error"),
        ("tool-known", 2, "completed"),
        ("tool-missing", 2, "completed"),
        ("tool-stop", 2, "stopped"),
        ("retry-known", 2, "completed"),
        ("retry-stop", 2, "stopped"),
        ("retry-broken", 2, "error"),
    ],
)
def test_record_counts_requests_even_without_a_reply(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, case: str, starts: int, outcome: str
) -> None:
    sample = tmp_path / "workspace" / "receipt.txt"
    sample.parent.mkdir()
    sample.write_bytes(b"private content")
    model = _Requests(started=threading.Event(), case=case)
    with _client_lg(tmp_path, monkeypatch, model) as client:
        with client.websocket_connect("/ws/receipt") as ws:
            _receive_until(ws, "history")
            ws.send_json({"type": "user_message", "text": "synthetic prompt"})
            if outcome == "stopped":
                assert model.started.wait(timeout=10)
                if case == "tool-stop":
                    assert _receive_until(ws, "agent_delta")[-1]["text"] == "fragment"
                ws.send_json({"type": "stop"})
            events = _receive_until(ws, "error" if outcome == "error" else "tasks_changed")
            client.portal.call(_settle)

    replies = [m["text"] for m in events if m["type"] == "agent_message"]
    assert model.starts == starts
    if outcome == "stopped":
        assert model.cancelled == 1 and "[stopped]" in replies[0]
    elif outcome == "error":
        assert not replies
        assert any(m["type"] == "agent_delta" and m["text"] == "fragment" for m in events)
    else:
        assert replies == ["answer"]
    text = turns_path(tmp_path / "state").read_text(encoding="utf-8")
    for secret in (
        "synthetic prompt",
        "fragment",
        "synthetic break",
        "receipt.txt",
        "private content",
    ):
        assert secret not in text
    row = json.loads(text)
    assert (row["outcome"], row["model_calls"]) == (outcome, starts)
    assert row["error"] == ("ConnectionError" if outcome == "error" else None)
    assert row["tools"] == ({"Read": {"calls": 1, "errors": 0}} if case.startswith("tool-") else {})
    assert sample.read_bytes() == b"private content"
    expected = (28, 3, 6) if case == "tool-known" else (None, None, None)
    assert tuple(row[key] for key in _FIELDS) == expected
    if case == "retry-stop":
        _check_reopen(tmp_path, monkeypatch, row)


def _check_reopen(root: Path, patch: pytest.MonkeyPatch, row: dict[str, Any]) -> None:
    zero = {
        "input_tokens": 0,
        "output_tokens": 0,
        "total_tokens": 0,
        "input_token_details": {"cache_read": 0},
    }
    control = FakeToolCallingChatModel(responses=[AIMessage(content="next", usage_metadata=zero)])
    with _client_lg(root, patch, control) as client:
        with client.websocket_connect("/ws/receipt") as ws:
            _receive_until(ws, "history")
            endpoint = "/api/threads/receipt/failed-turns"
            [entry] = client.get(endpoint).json()["turns"]
            saved = client.post(endpoint + "/export", json={"started": row["started"]})
            assert saved.json()["turn"] == entry["turn"]
            for key in ("started", "outcome", "error", "model_calls", *_FIELDS):
                assert entry["turn"][key] == row[key]
            assert not control.received
            ws.send_json({"type": "user_message", "text": "next prompt"})
            _receive_until(ws, "tasks_changed")
            client.portal.call(_settle)
    text = turns_path(root / "state").read_text(encoding="utf-8")
    old, new = map(json.loads, text.splitlines())
    assert old == row
    assert len(control.received) == new["model_calls"] == 1
    assert new["outcome"] == "completed"
    assert tuple(new[key] for key in _FIELDS) == (0, 0, 0)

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

from coscribe.conversation import session
from coscribe.conversation.turn_record import turns_path
from coscribe.runtime_lg import resolve_chat_model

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
            history = _receive_until(ws, "history")[-1]
            if row["outcome"] == "error":
                assert "fragment" not in json.dumps(history)
                assert "receipt.txt" not in json.dumps(history)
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


@pytest.mark.parametrize(
    ("ending", "outcome"),
    [
        ("eof", "error"),
        ("cut-tool", "error"),
        ("break", "error"),
        ("recover-unknown", "completed"),
        ("recover-known", "completed"),
        ("recover-tool", "completed"),
        ("stop-before", "stopped"),
        ("stop-after", "stopped"),
        ("done", "completed"),
        ("finish", "completed"),
        ("tool", "completed"),
    ],
)
def test_custom_chat_stream_at_the_socket(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, ending: str, outcome: str
) -> None:
    import httpx2 as sdk_httpx

    sample = tmp_path / "workspace" / "receipt.txt"
    sample.parent.mkdir()
    sample.write_bytes(b"private content")
    config = tmp_path / "providers.json"
    provider = {"base_url": "https://synthetic.invalid/v1", "api_key": "synthetic"}
    config.write_text(json.dumps({"providers": {"gateway": provider}}), encoding="utf-8")
    started = threading.Event()
    responses: list[sdk_httpx.Response] = []
    requests: list[dict[str, Any]] = []

    def frame(**fields: Any) -> bytes:
        return f"data: {json.dumps(fields)}\n\n".encode()

    class Body(sdk_httpx.AsyncByteStream):
        async def __aiter__(self) -> AsyncIterator[bytes]:
            started.set()
            if ending == "stop-before":
                await asyncio.Event().wait()
            tool = ending in {"tool", "cut-tool", "recover-tool"} and len(responses) == 1
            call = {
                "index": 0,
                "id": "c1",
                "type": "function",
                "function": {"name": "Read", "arguments": '{"path":"receipt.txt"}'},
            }
            recover = ending.startswith("recover-")
            cut = recover and len(responses) == (2 if ending == "recover-tool" else 1)
            text = "discarded fragment" if cut else "fragment"
            delta = {"tool_calls": [call]} if tool else {"content": text}
            yield frame(choices=[{"index": 0, "delta": delta}])
            if cut:
                if ending == "recover-known":
                    yield frame(
                        choices=[],
                        usage={
                            "prompt_tokens": 7,
                            "completion_tokens": 2,
                            "total_tokens": 9,
                            "prompt_tokens_details": {"cached_tokens": 1},
                        },
                    )
                return  # No terminal signal: the first invocation must be discarded.
            if ending == "stop-after":
                await asyncio.Event().wait()
            if ending == "break":
                raise sdk_httpx.ReadError("synthetic break")
            if ending == "done":
                yield b"data: [DO"
                yield b"NE]\r\n\r\n"
            if ending in {"finish", "tool"} or recover:
                reason = "tool_calls" if tool else "stop"
                yield frame(choices=[{"index": 0, "delta": {}, "finish_reason": reason}])
                yield frame(
                    choices=[],
                    usage={
                        "prompt_tokens": 11,
                        "completion_tokens": 4,
                        "total_tokens": 15,
                        "prompt_tokens_details": {"cached_tokens": 3},
                    },
                )

    def respond(request: sdk_httpx.Request) -> sdk_httpx.Response:
        assert str(request.url) == "https://synthetic.invalid/v1/chat/completions"
        payload = json.loads(request.content)
        assert payload["stream_options"] == {"include_usage": True}
        requests.append(payload)
        response = sdk_httpx.Response(
            200, headers={"content-type": "text/event-stream"}, stream=Body()
        )
        responses.append(response)
        return response

    transport = sdk_httpx.MockTransport(respond)
    monkeypatch.setattr(sdk_httpx.AsyncClient, "_transport_for_url", lambda *_: transport)
    with _client_lg(
        tmp_path,
        monkeypatch,
        FakeToolCallingChatModel(responses=[]),
        default_model="gateway:synthetic",
        providers_config_path=config,
    ) as client:
        # The fixture normally substitutes a scripted model for every saved connection.
        monkeypatch.setattr(session, "resolve_chat_model", resolve_chat_model)
        with client.websocket_connect("/ws/receipt") as ws:
            _receive_until(ws, "history")
            ws.send_json({"type": "user_message", "text": "synthetic prompt"})
            if outcome == "stopped":
                assert started.wait(timeout=10)
                if ending == "stop-after":
                    assert _receive_until(ws, "agent_delta")[-1]["text"] == "fragment"
                ws.send_json({"type": "stop"})
            events = []
            while not events or events[-1]["type"] not in {"error", "tasks_changed"}:
                events.append(ws.receive_json())
            client.portal.call(_settle)

    row = json.loads(turns_path(tmp_path / "state").read_text(encoding="utf-8"))
    recovered = ending.startswith("recover-")
    count = 2 if recovered or ending in {"tool", "eof", "cut-tool", "break"} else 1
    if ending == "recover-tool":
        count = 3
    assert row["outcome"] == outcome
    assert row["model_calls"] == len(responses) == count
    assert all(response.is_closed for response in responses)
    assert row["tools"] == (
        {"Read": {"calls": 1, "errors": 0}} if ending in {"tool", "recover-tool"} else {}
    )
    assert sample.read_bytes() == b"private content"
    expected = (11 * count, 3 * count, 4 * count) if ending in {"finish", "tool"} else (None,) * 3
    if ending == "recover-known":
        expected = (18, 4, 6)  # Both invocations reported usage, not just the replacement.
    assert tuple(row[key] for key in _FIELDS) == expected
    replies = [e["text"] for e in events if e["type"] == "agent_message"]
    if outcome == "error":
        assert not replies and events[-1]["type"] == "error"
        assert row["error"] == "ModelReplyInterrupted"
        assert events[-1]["reply_failure"] == "interrupted"
        assert "one retry" in events[-1]["message"]
        assert requests[0] == requests[1]
        assert not any(
            e["type"] in {"approval_required", "tool_started", "tool_result"} for e in events
        )
        deltas = [e for e in events if e["type"] == "agent_delta"]
        # EOF and I/O failure stream text twice. The cut-tool attempt has only a
        # draft tool call, so only its second, text-producing attempt needs a text reset.
        assert [e["text"] for e in deltas] == (
            ["fragment", ""] if ending == "cut-tool" else ["fragment", "", "fragment", ""]
        )
        attempted = []
        for fragment, reset in zip(deltas[::2], deltas[1::2], strict=True):
            assert fragment["attempt_id"] and reset["attempt_id"] == fragment["attempt_id"]
            assert reset["reset"] is True
            attempted.append(fragment["attempt_id"])
        assert len(set(attempted)) == len(attempted)
    elif outcome == "stopped":
        assert "[stopped]" in replies[0] and row["error"] is None
    else:
        assert replies == ["fragment"]
        assert row["error"] is None
    if recovered:
        assert requests[-2] == requests[-1]
        assert not any(e["type"] == "error" for e in events)
        if ending == "recover-tool":
            [result] = [e for e in events if e["type"] == "tool_result"]
            assert result["tool_name"] == "Read" and result["is_error"] is False
            assert any(m["role"] == "tool" for m in requests[-1]["messages"])
        else:
            assert not any(e["type"] in {"tool_started", "tool_result"} for e in events)
        failed, reset, replacement = [e for e in events if e["type"] == "agent_delta"]
        assert [failed["text"], reset["text"], replacement["text"]] == [
            "discarded fragment",
            "",
            "fragment",
        ]
        assert reset["reset"] is True and reset["attempt_id"] == failed["attempt_id"]
        assert replacement["attempt_id"] != failed["attempt_id"]
    if ending in {"eof", "break", "done", "finish"}:
        assert any(e["type"] == "agent_delta" and e["text"] == "fragment" for e in events)
    if outcome != "completed":
        _check_reopen(tmp_path, monkeypatch, row)

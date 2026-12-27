"""Native Messages streaming should account for each input and output token once."""

from __future__ import annotations

import asyncio
import json
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import pytest

from coscribe.conversation.turn_record import turns_path
from coscribe.runtime_lg import resolve_chat_model
from coscribe.web import app as web_app
from coscribe.web.app import create_app_lg

from .helpers import TokenClient, _FakeContextWindowClient, _settings, _turn_event

_MODEL = "claude-3-5-sonnet-latest"
_PARTS = ["Garden ", "ready."]


def _event(kind: str, **fields: Any) -> bytes:
    data = json.dumps({"type": kind, **fields})
    return f"event: {kind}\ndata: {data}\n\n".encode()


def _reply(*, start: dict[str, int] | None = None, final: dict[str, int] | None = None) -> bytes:
    message = {
        "id": "msg_garden",
        "type": "message",
        "role": "assistant",
        "model": _MODEL,
        "content": [],
        "stop_reason": None,
        "stop_sequence": None,
        "usage": start
        if start is not None
        else {
            "input_tokens": 11,
            "cache_read_input_tokens": 3,
            "cache_creation_input_tokens": 2,
            "output_tokens": 1,
        },
    }
    return b"".join(
        [
            _event("message_start", message=message),
            _event("content_block_start", index=0, content_block={"type": "text", "text": ""}),
            *(
                _event("content_block_delta", index=0, delta={"type": "text_delta", "text": text})
                for text in _PARTS
            ),
            _event("content_block_stop", index=0),
            # The final output count includes the token already reported at message_start.
            _event(
                "message_delta",
                delta={"stop_reason": "end_turn", "stop_sequence": None},
                usage=final if final is not None else {"output_tokens": 4},
            ),
            _event("message_stop"),
        ]
    )


@contextmanager
def _messages_endpoint(*replies: bytes) -> Iterator[tuple[str, list[tuple[str, str, bool]]]]:
    requests: list[tuple[str, str, bool]] = []
    pending = iter(replies or (_reply(),))

    class Handler(BaseHTTPRequestHandler):
        timeout = 10

        def log_message(self, *_args: Any) -> None:
            pass

        def do_POST(self) -> None:
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            requests.append((urlsplit(self.path).path, body["model"], body["stream"]))
            if (reply := next(pending, None)) is None:
                self.send_error(400)
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Content-Length", str(len(reply)))
            self.end_headers()
            self.wfile.write(reply)

    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}", requests
        finally:
            server.shutdown()
            worker.join(timeout=5)
            assert not worker.is_alive()


def _configure(monkeypatch: pytest.MonkeyPatch, url: str) -> None:
    monkeypatch.delenv("ANTHROPIC_API_URL", raising=False)
    monkeypatch.setenv("ANTHROPIC_BASE_URL", url)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "synthetic-fixture-only")


async def _settle() -> None:
    # The terminal frame can arrive before the local turn record is written.
    async with asyncio.timeout(20):
        for name in ("ChatSessionLG.handle_user_message", "CheckpointUpkeep._prune"):
            for task in tuple(asyncio.all_tasks()):
                if getattr(task.get_coro(), "__qualname__", "") == name:
                    await asyncio.shield(task)


def test_anthropic_stream_counts_cached_input_and_cumulative_output_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sample = tmp_path / "workspace" / "garden.txt"
    sample.parent.mkdir()
    sample.write_bytes(b"synthetic garden notes")
    # Keep the separate context-window lookup local. The configured chat adapter uses the SDK.
    monkeypatch.setattr(web_app, "LLMClient", lambda **_kwargs: _FakeContextWindowClient())
    with _messages_endpoint() as (url, requests):
        _configure(monkeypatch, url)
        settings = _settings(
            tmp_path,
            default_model=f"anthropic:{_MODEL}",
            providers_config_path=tmp_path / "providers.json",
        )
        with TokenClient(create_app_lg(settings)) as client:
            with client.websocket_connect("/ws/garden") as ws:
                assert _turn_event(ws)["type"] == "state"
                assert _turn_event(ws)["type"] == "history"
                ws.send_json({"type": "user_message", "text": "Give a short garden update."})
                frames = []
                for _ in range(40):
                    frames.append(_turn_event(ws))
                    if frames[-1]["type"] == "tasks_changed":
                        break
                assert frames[-1]["type"] == "tasks_changed"
                client.portal.call(_settle)

    assert requests == [("/v1/messages", _MODEL, True)]
    assert sample.read_bytes() == b"synthetic garden notes"
    assert [e["text"] for e in frames if e["type"] == "agent_delta"] == _PARTS
    assert [e["text"] for e in frames if e["type"] == "agent_message"] == ["".join(_PARTS)]
    assert not any(e["type"] in {"tool_started", "tool_result", "error"} for e in frames)
    [row] = map(json.loads, turns_path(tmp_path / "state").read_text(encoding="utf-8").splitlines())
    assert (row["outcome"], row["model_calls"], row["tools"]) == ("completed", 1, {})
    usage = [e for e in frames if e["type"] == "usage"]
    expected = {
        "type": "usage",
        "input_tokens": 16,
        "cache_read_tokens": 3,
        "cache_hit_rate": 3 / 16,
        "total_tokens": 20,
    }
    # The final socket event may repeat when the app publishes the completed turn.
    assert usage
    assert (usage, row["input_tokens"], row["cached_tokens"], row["output_tokens"]) == (
        [expected] * len(usage),
        16,
        3,
        4,
    )


async def test_interleaved_anthropic_streams_keep_explicit_and_omitted_counts_distinct(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    updated = _reply(final={"input_tokens": 15, "cache_read_input_tokens": 0, "output_tokens": 6})
    uncached = _reply(start={"input_tokens": 8, "output_tokens": 1})
    with _messages_endpoint(updated, uncached, _reply()) as (url, requests):
        _configure(monkeypatch, url)
        model = resolve_chat_model(f"anthropic:{_MODEL}")
        first = model.astream("First garden")
        # Pause after message_start so both streams use the same model at once.
        assert (await anext(first)).usage_metadata is None
        second = [
            c.usage_metadata async for c in model.astream("Second garden") if c.usage_metadata
        ]
        resumed = [c.usage_metadata async for c in first if c.usage_metadata]
        disabled = [
            c.usage_metadata async for c in model.astream("Third garden", stream_usage=False)
        ]

    assert requests == [("/v1/messages", _MODEL, True)] * 3
    [one], [two] = resumed, second
    # A new total replaces the first report. The two cache creation tokens still count.
    assert (one["input_tokens"], one["output_tokens"], one["total_tokens"]) == (17, 6, 23)
    assert one["input_token_details"]["cache_read"] == 0
    assert (two["input_tokens"], two["output_tokens"], two["total_tokens"]) == (8, 4, 12)
    assert "cache_read" not in two["input_token_details"]
    assert disabled and all(usage is None for usage in disabled)

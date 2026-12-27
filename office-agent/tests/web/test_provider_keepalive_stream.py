"""A healthy, initially quiet Chat Completions stream over real local HTTP."""

from __future__ import annotations

import asyncio
import json
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

from coscribe.conversation.turn_record import turns_path
from coscribe.runtime import store_secret
from coscribe.web import app as web_app
from coscribe.web.app import create_app_lg

from .helpers import (
    TokenClient,
    _FakeContextWindowClient,
    _install_fake_keyring,
    _settings,
    _turn_event,
)

_PROMPT = "Answer with the synthetic fixture text."
_FIRST = "Healthy "
_LAST = "stream."
_USAGE = {
    "prompt_tokens": 11,
    "completion_tokens": 4,
    "total_tokens": 15,
    "prompt_tokens_details": {"cached_tokens": 3},
}


def _frame(
    delta: dict[str, Any] | None = None,
    *,
    reason: str | None = None,
    usage: dict[str, Any] | None = None,
) -> bytes:
    body: dict[str, Any] = {
        "id": "e2-healthy",
        "object": "chat.completion.chunk",
        "created": 1,
        "model": "fixture-model",
        "choices": [] if delta is None else [{"index": 0, "delta": delta, "finish_reason": reason}],
    }
    if usage is not None:
        body["usage"] = usage
    return f"data: {json.dumps(body)}\n\n".encode()


@dataclass
class _Exchange:
    requests: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    prelude_sent: threading.Event = field(default_factory=threading.Event)
    send_text: threading.Event = field(default_factory=threading.Event)
    send_tail: threading.Event = field(default_factory=threading.Event)
    finished: threading.Event = field(default_factory=threading.Event)


@contextmanager
def _healthy_server() -> Iterator[tuple[str, _Exchange]]:
    exchange = _Exchange()
    gate = threading.Lock()
    prelude = [
        b": queued\n\n",
        _frame({"role": "assistant"}),
        _frame({"content": ""}),
        _frame(),
        b": still thinking\n\n",
    ]
    first = _frame({"content": _FIRST})
    tail = [
        _frame({"content": _LAST}),
        _frame({}, reason="stop"),
        # The finish reason is not the end of the provider's accounting.
        _frame(usage=_USAGE),
        b"data: [DONE]\n\n",
    ]

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *_args: Any) -> None:
            # Do not print even the fixture's message bodies or headers.
            return

        def do_POST(self) -> None:
            with gate:
                exchange.requests.append(self.path)
                number = len(exchange.requests)
            headers_sent = False
            try:
                assert number == 1 and self.path == "/v1/chat/completions"
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                assert body["model"] == "fixture-model" and body["stream"] is True
                assert body["stream_options"] == {"include_usage": True}
                assert body["messages"][-1]["role"] == "user"

                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Content-Length", str(sum(map(len, [*prelude, first, *tail]))))
                self.send_header("Connection", "close")
                self.end_headers()
                headers_sent = True

                def send(packets: list[bytes]) -> None:
                    for packet in packets:
                        self.wfile.write(packet)
                        self.wfile.flush()

                send(prelude)
                exchange.prelude_sent.set()
                # Event gates establish the order without a sleep or a product timeout change.
                assert exchange.send_text.wait(timeout=20), "fixture never released the text"
                send([first])
                assert exchange.send_tail.wait(timeout=20), "first text never reached the chat"
                send(tail)
            except (AssertionError, KeyError, OSError, TypeError, ValueError) as exc:
                exchange.errors.append(type(exc).__name__)
                if not headers_sent:
                    self.send_error(400, "Unexpected synthetic request")
            finally:
                self.close_connection = True
                if number == 1:
                    exchange.finished.set()

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}/v1", exchange
    finally:
        exchange.send_text.set()
        exchange.send_tail.set()
        server.shutdown()
        server.server_close()
        worker.join(timeout=5)
        assert not worker.is_alive()
        if exchange.requests:
            assert exchange.finished.wait(timeout=5)


async def _settle() -> None:
    # Terminal socket events can precede the local turn record and checkpoint pruning.
    for name in ("ChatSessionLG.handle_user_message", "CheckpointUpkeep._prune"):
        for task in tuple(asyncio.all_tasks()):
            if getattr(task.get_coro(), "__qualname__", "") == name:
                await asyncio.shield(task)


def test_healthy_keepalive_and_empty_chunks_can_finish_and_reopen(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    sample = workspace / "unchanged.txt"
    sample.write_bytes(b"ordinary synthetic file")

    # Use the existing in-memory test keyring; no real credential or model substitution.
    _install_fake_keyring(monkeypatch)
    ref = store_secret("custom-provider:e2-healthy", "synthetic-fixture-not-a-real-key")
    assert isinstance(ref, dict)
    # Only the unrelated context-window metadata lookup is replaced, as in E2.
    monkeypatch.setattr(web_app, "LLMClient", lambda **_kwargs: _FakeContextWindowClient())

    with _healthy_server() as (base_url, exchange):
        config = tmp_path / "providers.json"
        config.write_text(
            json.dumps(
                {
                    "providers": {
                        "e2-healthy": {
                            "base_url": base_url,
                            "api_key": ref,
                            "api_format": "chat_completions",
                            "default_model": "fixture-model",
                        }
                    }
                }
            ),
            encoding="utf-8",
        )

        def app() -> Any:
            return create_app_lg(
                _settings(
                    tmp_path,
                    default_model="e2-healthy:fixture-model",
                    providers_config_path=config,
                )
            )

        frames: list[dict[str, Any]] = []
        with TokenClient(app()) as client:
            with client.websocket_connect("/ws/e2-healthy") as ws:
                assert _turn_event(ws)["type"] == "state"
                history = _turn_event(ws)
                assert history["type"] == "history" and not history["entries"]
                ws.send_json({"type": "user_message", "text": _PROMPT})
                try:
                    assert exchange.prelude_sent.wait(timeout=20)
                    assert exchange.requests == ["/v1/chat/completions"]
                    exchange.send_text.set()
                    for _ in range(60):
                        event = _turn_event(ws)
                        frames.append(event)
                        if event["type"] == "agent_delta":
                            if not exchange.send_tail.is_set():
                                # The tail is still held at the provider: prove actual live text
                                # after its quiet prelude, rather than an end-of-stream reply.
                                assert event["text"] == _FIRST
                                exchange.send_tail.set()
                        if event["type"] == "tasks_changed":
                            break
                    assert frames[-1]["type"] == "tasks_changed"
                finally:
                    exchange.send_text.set()
                    exchange.send_tail.set()
                client.portal.call(_settle)

        assert exchange.finished.wait(timeout=5)
        assert exchange.errors == []
        assert exchange.requests == ["/v1/chat/completions"]
        assert "".join(e["text"] for e in frames if e["type"] == "agent_delta") == _FIRST + _LAST
        assert [e["text"] for e in frames if e["type"] == "agent_message"] == [_FIRST + _LAST]
        assert not any(e["type"] in {"tool_started", "tool_result", "error"} for e in frames)
        usage = [e for e in frames if e["type"] == "usage"]
        expected = {
            "type": "usage",
            "total_tokens": 15,
            "cache_read_tokens": 3,
            "input_tokens": 11,
            "cache_hit_rate": 3 / 11,
        }
        # The normal post-turn event may repeat the same final usage for the client.
        assert usage and all(e == expected for e in usage)
        record = turns_path(tmp_path / "state")
        [row] = map(json.loads, record.read_text(encoding="utf-8").splitlines())
        assert (row["outcome"], row["model_calls"], row["tools"]) == ("completed", 1, {})
        assert (row["input_tokens"], row["cached_tokens"], row["output_tokens"]) == (11, 3, 4)

        # Recreate the application, not just the socket, and request ordinary history.
        with TokenClient(app()) as client:
            with client.websocket_connect("/ws/e2-healthy") as ws:
                assert _turn_event(ws)["type"] == "state"
                history = _turn_event(ws)
                assert history["type"] == "history"
                assert [(e["kind"], e["text"]) for e in history["entries"]] == [
                    ("user", _PROMPT),
                    ("agent", _FIRST + _LAST),
                ]

        assert exchange.requests == ["/v1/chat/completions"]
        assert exchange.errors == []
        assert [
            json.loads(line)
            for line in turns_path(tmp_path / "state").read_text(encoding="utf-8").splitlines()
        ] == [row]
    assert sample.read_bytes() == b"ordinary synthetic file"

"""A real local HTTP/SSE Chat Completions contract, no external provider."""

from __future__ import annotations

import asyncio
import hashlib
import json
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

from coscribe.runtime import store_secret
from coscribe.web import app as web_app
from coscribe.web.app import create_app_lg

from .helpers import TokenClient, _FakeContextWindowClient, _install_fake_keyring, _settings

_PATHS = {"call_left": "left.txt", "call_right": "right.txt"}
_MARKERS = {"call_left": "SYNTHETIC-LEFT-417", "call_right": "SYNTHETIC-RIGHT-839"}


def _packet(request_no: int, delta: dict[str, Any], reason: str | None = None) -> bytes:
    body = {
        "id": f"e2-contract-{request_no}",
        "object": "chat.completion.chunk",
        "created": 1,
        "model": "fixture-model",
        "choices": [{"index": 0, "delta": delta, "finish_reason": reason}],
    }
    return f"data: {json.dumps(body)}\n\n".encode()


def _split_calls() -> list[bytes]:
    # Alternate indices; args are incomplete until their respective last fragment.
    return [
        _packet(
            1,
            {
                "role": "assistant",
                "tool_calls": [
                    {
                        "index": 0,
                        "id": "call_left",
                        "type": "function",
                        "function": {"name": "Read", "arguments": '{"path":"left.'},
                    }
                ],
            },
        ),
        _packet(
            1,
            {
                "tool_calls": [
                    {
                        "index": 1,
                        "id": "call_right",
                        "type": "function",
                        "function": {"name": "Read", "arguments": '{"pa'},
                    }
                ]
            },
        ),
        _packet(1, {"tool_calls": [{"index": 0, "function": {"arguments": 'txt"}'}}]}),
        _packet(1, {"tool_calls": [{"index": 1, "function": {"arguments": 'th":"right.txt"}'}}]}),
        _packet(1, {}, "tool_calls"),
        b"data: [DONE]\n\n",
    ]


@contextmanager
def _server() -> Iterator[tuple[str, list[dict[str, Any]], list[str], float]]:
    receipts: list[dict[str, Any]] = []
    errors: list[str] = []
    gate = threading.Lock()
    clock = time.monotonic()

    def elapsed_ms() -> int:
        return round((time.monotonic() - clock) * 1000)

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *_args: Any) -> None:
            # Neither request bodies nor headers (even synthetic ones) belong in logs.
            return

        def do_POST(self) -> None:
            now = elapsed_ms()
            with gate:
                n = len(receipts) + 1
                receipt: dict[str, Any] = {"request": n, "dispatch_ms": now, "path": self.path}
                receipts.append(receipt)
            try:
                assert self.path == "/v1/chat/completions"
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                assert body.get("stream") is True
                assert body.get("model") == "fixture-model"
                assert "Read" in {tool["function"]["name"] for tool in body["tools"]}
                messages = body["messages"]
                if n == 1:
                    assert not any(m.get("role") == "tool" for m in messages)
                    packets = _split_calls()
                elif n == 2:
                    calls = [
                        c
                        for m in messages
                        if m.get("role") == "assistant"
                        for c in m.get("tool_calls", [])
                    ]
                    assert len(calls) == 2
                    assert {
                        c["id"]: json.loads(c["function"]["arguments"])["path"] for c in calls
                    } == _PATHS
                    assert all(c["function"]["name"] == "Read" for c in calls)
                    results = [m for m in messages if m.get("role") == "tool"]
                    assert len(results) == 2
                    by_id = {m["tool_call_id"]: json.dumps(m["content"]) for m in results}
                    assert by_id.keys() == _MARKERS.keys()
                    for call_id, marker in _MARKERS.items():
                        assert marker in by_id[call_id]
                        assert all(
                            other not in by_id[call_id]
                            for other in _MARKERS.values()
                            if other != marker
                        )
                    receipt["verified_result_ids"] = sorted(by_id)
                    packets = [
                        _packet(2, {"role": "assistant", "content": "Both reads matched."}),
                        _packet(2, {}, "stop"),
                        b"data: [DONE]\n\n",
                    ]
                else:
                    raise AssertionError("extra provider request")
            except (AssertionError, KeyError, TypeError, ValueError) as exc:
                errors.append(type(exc).__name__)
                self.send_error(400, "Unexpected synthetic request")
                return

            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Content-Length", str(sum(map(len, packets))))
            self.send_header("Connection", "close")
            self.end_headers()
            receipt["headers_ms"] = elapsed_ms()
            for i, packet in enumerate(packets):
                # Each provider event is emitted independently, including interleaved tool chunks.
                self.wfile.write(packet)
                self.wfile.flush()
                if i == 0:
                    receipt["first_data_ms"] = elapsed_ms()
            receipt["terminal_ms"] = elapsed_ms()
            self.close_connection = True

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    httpd.daemon_threads = True
    worker = threading.Thread(target=httpd.serve_forever, name="e2-fixture-http", daemon=True)
    worker.start()
    try:
        yield f"http://127.0.0.1:{httpd.server_port}/v1", receipts, errors, clock
    finally:
        httpd.shutdown()
        httpd.server_close()
        worker.join(timeout=5)
        assert not worker.is_alive()


async def _finish_turn() -> None:
    # Real terminal WS frame can precede local record completion.
    for name in ("ChatSessionLG.handle_user_message", "CheckpointUpkeep._prune"):
        for task in tuple(asyncio.all_tasks()):
            if getattr(task.get_coro(), "__qualname__", "") == name:
                await asyncio.shield(task)


def test_parallel_split_read_arguments_reach_the_correct_tool_results(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    for call_id, path in _PATHS.items():
        (workspace / path).write_text(_MARKERS[call_id], encoding="utf-8")
    originals = {
        path: hashlib.sha256((workspace / path).read_bytes()).hexdigest()
        for path in _PATHS.values()
    }

    # The SDK requires a nonempty placeholder; store it only in the existing in-memory test
    # keyring. The normal provider loader and model resolver run, no fake model is injected.
    _install_fake_keyring(monkeypatch)
    ref = store_secret("custom-provider:e2-local", "synthetic-fixture-not-a-real-key")
    assert isinstance(ref, dict)
    monkeypatch.setattr(web_app, "LLMClient", lambda **_kwargs: _FakeContextWindowClient())

    with _server() as (base_url, receipts, errors, clock):
        path = tmp_path / "providers.json"
        path.write_text(
            json.dumps(
                {
                    "providers": {
                        "e2-local": {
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
        settings = _settings(
            tmp_path, default_model="e2-local:fixture-model", providers_config_path=path
        )
        frames = []
        phases = []
        with TokenClient(create_app_lg(settings)) as client:
            with client.websocket_connect("/ws/e2-parallel") as ws:
                assert ws.receive_json()["type"] == "state"
                assert ws.receive_json()["type"] == "history"
                ws.send_json({"type": "user_message", "text": "Read the two synthetic files."})
                for _ in range(60):
                    msg = ws.receive_json()
                    frames.append(msg)
                    kind = msg["type"]
                    if kind in {
                        "tool_started",
                        "tool_result",
                        "agent_delta",
                        "agent_message",
                        "error",
                    }:
                        phases.append(
                            {"type": kind, "at_ms": round((time.monotonic() - clock) * 1000)}
                        )
                    if kind in {"tasks_changed", "error"}:
                        break
                assert frames[-1]["type"] == "tasks_changed"
                client.portal.call(_finish_turn)

        assert errors == [] and len(receipts) == 2
        assert receipts[1]["verified_result_ids"] == sorted(_PATHS)
        assert len([m for m in frames if m["type"] == "tool_started"]) == 2
        results = [m for m in frames if m["type"] == "tool_result"]
        assert len(results) == 2
        assert {r["arguments"]["path"] for r in results} == set(_PATHS.values())
        for r in results:
            assert r["tool_name"] == "Read" and not r["is_error"]
            call_id = next(cid for cid, p in _PATHS.items() if p == r["arguments"]["path"])
            content = json.dumps(r["result"])
            assert _MARKERS[call_id] in content
            assert all(
                other not in content for other in _MARKERS.values() if other != _MARKERS[call_id]
            )
        assert [m["text"] for m in frames if m["type"] == "agent_message"] == [
            "Both reads matched."
        ]

    after = {
        path: hashlib.sha256((workspace / path).read_bytes()).hexdigest() for path in originals
    }
    assert after == originals
    print(
        "E2_RECEIPT",
        json.dumps(
            {
                "requests": receipts,
                "visible_phases": phases,
                "tool_results": len(results),
                "matched_call_ids": sorted(_PATHS),
                "original_hashes": originals,
                "unchanged": after == originals,
            },
            sort_keys=True,
        ),
        flush=True,
    )

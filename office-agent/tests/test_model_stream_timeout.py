"""Bug 47 in #1609: a slow model's stream timeout ended turns with the library's own advice."""

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import httpx2
import openai
import pytest

pytest.importorskip("langchain_openai")

from langchain_openai.chat_models._client_utils import StreamChunkTimeoutError  # noqa: E402

from coscribe.conversation.session import ChatSessionLG  # noqa: E402
from coscribe.conversation.turn_stream import TurnStreamer  # noqa: E402
from coscribe.conversation.turn_text import turn_error_text  # noqa: E402
from coscribe.runtime_lg import chat_turn  # noqa: E402
from coscribe.runtime_lg.providers import resolve_chat_model  # noqa: E402

_TIMEOUT = StreamChunkTimeoutError(120.0, model_name="deepseek-flash", chunks_received=0)


@pytest.mark.parametrize("api_format", ["", "chat_completions", "responses", "azure"])
def test_custom_models_wait_for_a_queued_provider(
    api_format: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("LANGCHAIN_OPENAI_STREAM_CHUNK_TIMEOUT_S", "120")
    config = {"base_url": "https://api.deepseek.com", "api_key": "k", "api_version": "2024-10-21"}
    if api_format:
        config["api_format"] = api_format
    model = resolve_chat_model("deepseek:deepseek-flash", {"deepseek": config})
    assert model.stream_chunk_timeout is None


def test_openais_own_model_waits_too(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    assert resolve_chat_model("openai:gpt-5").stream_chunk_timeout is None


_REQUEST = httpx2.Request("POST", "https://api.deepseek.com")


def _wrapped(cause: BaseException) -> openai.APIConnectionError:
    try:
        raise openai.APIConnectionError(request=_REQUEST) from cause
    except openai.APIConnectionError as exc:
        return exc


@pytest.mark.parametrize(
    "exc",
    [
        _TIMEOUT,
        openai.APITimeoutError(request=_REQUEST),
        _wrapped(httpx2.ReadError("connection reset")),
        httpx2.RemoteProtocolError("peer closed connection"),
        httpx.ReadTimeout("read timed out"),
    ],
)
def test_a_timeout_or_dropped_connection_shows_nothing(exc: BaseException) -> None:
    assert turn_error_text(exc) == ""


@pytest.mark.parametrize(
    "exc",
    [
        ValueError("Insufficient balance"),
        _wrapped(httpx2.ProxyError("407 Proxy Authentication Required")),
        _wrapped(httpx2.UnsupportedProtocol("Request URL is missing an 'http://' protocol.")),
        _wrapped(httpx2.ConnectError("Name or service not known")),
        httpx2.LocalProtocolError("Illegal header value"),
    ],
)
def test_errors_a_setting_fixes_still_show_their_message(exc: BaseException) -> None:
    assert turn_error_text(exc) == str(exc) != ""


class _Socket:
    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []

    async def send_json(self, event: dict[str, Any]) -> None:
        self.sent.append(event)


@pytest.mark.parametrize("with_receipt", [False, True])
async def test_a_stalled_stream_ends_the_turn_without_the_library_message(
    tmp_path: Path, with_receipt: bool
) -> None:
    async def stalled(_turn_input: Any, _websocket: Any) -> str:
        raise _TIMEOUT

    socket = _Socket()
    host = SimpleNamespace(_stream_turn=stalled)
    host._turn_streamer = TurnStreamer(host)
    turn_input = chat_turn.ChatInput("make a deck", False, tmp_path)
    receipts: list[tuple[str | None, bool]] = []

    async def saved(message_id: str | None, *, failed: bool = False) -> None:
        receipts.append((message_id, failed))

    await ChatSessionLG._run_model_turn(
        host, "make a deck", socket, turn_input, saved=saved if with_receipt else None
    )
    assert socket.sent == [{"type": "error", "message": ""}]
    assert receipts == ([(turn_input.message.id, True)] if with_receipt else [])

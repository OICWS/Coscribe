import pytest

pytest.importorskip("langchain_openai")

from coscribe.conversation.agent_assembly import (  # noqa: E402
    provider_session_id,
    providers_for_session,
)
from coscribe.runtime_lg.providers import resolve_chat_model, with_prompt_cache_key  # noqa: E402


def test_openai_gets_the_conversation_cache_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    monkeypatch.delenv("OPENAI_API_BASE", raising=False)
    monkeypatch.delenv("OPENAI_BASE_URL", raising=False)
    model = with_prompt_cache_key(resolve_chat_model("openai:gpt-5"), "thread-1")
    assert model.model_kwargs["prompt_cache_key"] == "thread-1"


def test_openai_compatible_providers_are_left_alone() -> None:
    providers = {"deepseek": {"base_url": "https://api.deepseek.com", "api_key": "k"}}
    model = with_prompt_cache_key(resolve_chat_model("deepseek:deepseek-flash", providers), "t")
    assert "prompt_cache_key" not in model.model_kwargs


async def test_a_custom_providers_chat_requests_carry_its_headers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import json

    import httpx2 as sdk_httpx

    seen: list[sdk_httpx.Request] = []

    def respond(request: sdk_httpx.Request) -> sdk_httpx.Response:
        seen.append(request)
        body = json.loads(request.content)
        return sdk_httpx.Response(
            200,
            json={
                "id": "chatcmpl-test",
                "object": "chat.completion",
                "created": 0,
                "model": body["model"],
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": "OK"},
                        "finish_reason": "stop",
                    }
                ],
            },
        )

    transport = sdk_httpx.MockTransport(respond)
    monkeypatch.setattr(
        sdk_httpx.AsyncClient, "_transport_for_url", lambda _client, _url: transport
    )
    providers = {
        "go": {
            "base_url": "https://opencode.ai/inference/go/openai/v1",
            "api_key": "sk-go",
            "header:X-Team": "team-{session_id}",
        }
    }

    conversation = providers_for_session(providers, "conversation-1")
    session_id = provider_session_id("conversation-1")
    await resolve_chat_model("go:kimi-k2", conversation).ainvoke("hi")
    await resolve_chat_model("go:kimi-k2", providers).ainvoke("hi")

    first, unnamed = seen
    assert first.url.path == "/inference/go/openai/v1/chat/completions"
    assert first.headers["authorization"] == "Bearer sk-go"
    assert first.headers["x-opencode-session"] == session_id
    assert first.headers["x-team"] == f"team-{session_id}"
    # A model asked for outside a conversation still gets an id, just its own.
    assert len(unnamed.headers["x-opencode-session"]) == 32
    assert unnamed.headers["x-opencode-session"] != session_id
    assert session_id.encode() not in first.content


@pytest.mark.parametrize("api_format", ["responses", "azure"])
def test_every_api_format_takes_the_headers(api_format: str) -> None:
    config = {
        "base_url": "https://gateway.example",
        "api_key": "k",
        "api_format": api_format,
        "api_version": "2024-10-21",
        "header:X-Route": "{session_id}",
    }
    model = resolve_chat_model("gw:m", providers_for_session({"gw": config}, "s1"))
    assert model.default_headers == {"X-Route": provider_session_id("s1")}

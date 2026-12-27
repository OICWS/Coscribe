"""Bugs 405 and 406 in #2065. Exercise the SDK down to its HTTP transport."""

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("langchain_openai")

import httpx2 as http  # noqa: E402

from coscribe.runtime_lg import review_action  # noqa: E402
from coscribe.runtime_lg.providers import for_conversation, resolve_chat_model  # noqa: E402
from coscribe.workflows.solidify import draft_workflow, revise_workflow  # noqa: E402
from tests.test_workflow_solidify import HISTORY, SAVED, TOOLS  # noqa: E402
from tests.web.helpers import FakeToolCallingChatModel, _client_lg, _settings  # noqa: E402


def _intercept(
    monkeypatch: pytest.MonkeyPatch, respond: Callable[[http.Request], http.Response]
) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "fixture")
    for key in ("OPENAI_BASE_URL", "OPENAI_API_BASE", "OPENAI_PROXY"):
        monkeypatch.delenv(key, raising=False)
    transport = http.MockTransport(respond)
    monkeypatch.setattr(http.AsyncClient, "_transport_for_url", lambda self, url: transport)


def _refused() -> http.Response:
    return http.Response(400, json={"error": {"message": "unsupported option"}})


def _answer(body: dict[str, Any], text: str) -> http.Response:
    return http.Response(
        200,
        json={
            "id": "chatcmpl-test",
            "object": "chat.completion",
            "created": 0,
            "model": body["model"],
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": text},
                    "finish_reason": "stop",
                }
            ],
        },
    )


def _chat_stream(body: dict[str, Any]) -> http.Response:
    # The same gateway accepts a tool round trip without effort and rejects it with effort.
    if "reasoning_effort" in body:
        return _refused()
    last = body["messages"][-1]
    delta: dict[str, Any] = {"role": "assistant"}
    if last["role"] == "tool":
        delta["content"] = last["content"]
    else:
        delta["tool_calls"] = [
            {
                "index": 0,
                "id": "call_test",
                "type": "function",
                "function": {"name": "connection_check", "arguments": "{}"},
            }
        ]
    event = {"id": "chatcmpl-test", "choices": [{"index": 0, "delta": delta}]}
    return http.Response(
        200,
        headers={"content-type": "text/event-stream"},
        text=f"data: {json.dumps(event)}\n\ndata: [DONE]\n\n",
    )


def _responses_stream(body: dict[str, Any]) -> http.Response:
    output = next((i["output"] for i in body["input"] if i["type"] == "function_call_output"), None)
    if output is None:
        event = {
            "type": "response.output_item.added",
            "output_index": 0,
            "item": {
                "type": "function_call",
                "id": "fc_test",
                "call_id": "call_test",
                "name": "connection_check",
                "arguments": "{}",
            },
        }
    else:
        event = {
            "type": "response.output_text.delta",
            "item_id": "msg_test",
            "output_index": 0,
            "content_index": 0,
            "delta": output,
            "logprobs": [],
        }
    done = {
        "type": "response.completed",
        "response": {
            "id": "resp_test",
            "model": body["model"],
            "status": "completed",
            "output": [],
        },
    }
    data = "".join(f"data: {json.dumps(e)}\n\n" for e in (event, done))
    return http.Response(200, headers={"content-type": "text/event-stream"}, text=data)


@pytest.mark.parametrize("name", ["gpt-5.5", "gpt-5.6-luna", "gpt-5.6-terra"])
async def test_native_reasoning_tools_stream_via_responses(
    name: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coscribe.web.routes.settings.provider_checks import _TOOL

    seen = []

    def respond(request: http.Request) -> http.Response:
        body = json.loads(request.content)
        seen.append(request.url.path)
        if request.url.path != "/v1/responses":
            return _refused()
        assert body["reasoning"]["effort"] == "xhigh" and "reasoning_effort" not in body
        assert body["tools"][0]["name"] == "connection_check"
        assert body["prompt_cache_key"] == "thread"
        assert body["store"] is False
        return _responses_stream(body)

    _intercept(monkeypatch, respond)
    model_id = f"openai:{name}"
    model, _, _ = for_conversation(resolve_chat_model(model_id), "thread", "extra", model_id)
    bound = model.bind_tools([_TOOL])
    chunks = [chunk async for chunk in bound.astream("Check")]
    assert seen == ["/v1/responses"]
    assert any(call["name"] == "connection_check" for chunk in chunks for call in chunk.tool_calls)


@pytest.mark.parametrize(
    "api_format,host",
    [
        ("chat_completions", "api.openai.com"),
        ("responses", "api.openai.com"),
        ("chat_completions", "gateway.example.test"),
    ],
)
def test_provider_probe_uses_configured_effort_and_chosen_protocol(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, api_format: str, host: str
) -> None:
    seen = []

    def respond(request: http.Request) -> http.Response:
        body = json.loads(request.content)
        seen.append(
            (
                request.url.path,
                body.get("reasoning_effort") or body.get("reasoning", {}).get("effort"),
            )
        )
        if request.url.path == "/v1/chat/completions":
            return _chat_stream(body)
        return _responses_stream(body)

    _intercept(monkeypatch, respond)
    with _client_lg(
        tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[]), default_effort="extra"
    ) as client:
        error = client.post(
            "/api/providers/test",
            json={
                "name": "example",
                "base_url": f"https://{host}/v1",
                "api_key": "fixture",
                "api_format": api_format,
                "model": "gpt-5.5",
            },
        ).json()["error"]
    if api_format == "responses":
        assert error is None
        assert seen == [("/v1/responses", "xhigh")] * 2
    elif host == "gateway.example.test":
        assert error is None
        assert seen == [("/v1/chat/completions", None)] * 2
    else:
        assert error and "HTTP 400" in error
        assert seen == [("/v1/chat/completions", "xhigh")]


async def test_doctor_sends_the_configured_effort_on_its_one_plain_request(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coscribe.web.routes.settings.doctor import check_model

    seen = []

    def respond(request: http.Request) -> http.Response:
        body = json.loads(request.content)
        seen.append((request.url.path, body.get("reasoning_effort")))
        return _answer(body, "OK")

    _intercept(monkeypatch, respond)
    settings = _settings(tmp_path, default_model="openai:gpt-5.5", default_effort="ultra")
    assert (await check_model(settings))["state"] == "ok"
    assert seen == [("/v1/chat/completions", "xhigh")]


@pytest.mark.parametrize("job", ["review", "draft", "revise"])
@pytest.mark.parametrize("name,temperature", [("gpt-6-luna", None), ("gpt-4o", 0)])
async def test_fixed_temperature_jobs_respect_the_native_model(
    monkeypatch: pytest.MonkeyPatch, name: str, temperature: int | None, job: str
) -> None:
    seen = []

    def respond(request: http.Request) -> http.Response:
        body = json.loads(request.content)
        seen.append(body.get("temperature", "absent"))
        if name == "gpt-6-luna" and "temperature" in body:
            return _refused()
        reply = {
            "review": "<block>no</block>",
            "draft": json.dumps({"name": "Audit", "workflow": SAVED, "notes": []}),
            "revise": json.dumps({"workflow": SAVED, "changes": ["Updated search"]}),
        }[job]
        return _answer(body, reply)

    _intercept(monkeypatch, respond)
    model = resolve_chat_model(f"openai:{name}")
    if job == "review":
        verdict = await review_action(
            model,
            tool_name="Write",
            arguments={},
            risk="WRITE_LOCAL",
            folders=[],
            user_requests="Write a report",
        )
        assert verdict is not None and verdict.allow
    elif job == "draft":
        draft = await draft_workflow(model, HISTORY, TOOLS)
        assert draft.name == "Audit"
    else:
        revision = await revise_workflow(model, "Audit", SAVED, "Update search", [], TOOLS)
        assert revision.changes == ["Updated search"]
    assert seen == ["absent" if temperature is None else temperature]
    assert model.temperature is None


async def test_review_does_not_infer_a_verdict_from_a_refusal(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _intercept(monkeypatch, lambda request: _refused())
    verdict = await review_action(
        resolve_chat_model("openai:gpt-6-luna"),
        tool_name="Write",
        arguments={},
        risk="WRITE_LOCAL",
        folders=[],
        user_requests="Write a report",
    )
    assert verdict is None


@pytest.mark.parametrize(
    "model_id,effort,override",
    [
        ("openai:gpt-5.5", "high", "OPENAI_API_BASE"),
        ("openai:gpt-5.5", "high", "OPENAI_BASE_URL"),
        ("openai:gpt-5.5", None, None),
        ("openai:gpt-5.4", "high", None),
    ],
)
async def test_unaffected_tool_calls_keep_chat_completions(
    monkeypatch: pytest.MonkeyPatch, model_id: str, effort: str | None, override: str | None
) -> None:
    from coscribe.web.routes.settings.provider_checks import _TOOL

    seen = []

    def respond(request: http.Request) -> http.Response:
        body = json.loads(request.content)
        seen.append((request.url.path, body.get("reasoning_effort")))
        return _answer(body, "OK")

    _intercept(monkeypatch, respond)
    if override:
        monkeypatch.setenv(override, "https://example.test/v1")
    model = resolve_chat_model(model_id)
    if effort:
        model, _, _ = for_conversation(model, "thread", effort, model_id)
    await model.bind_tools([_TOOL]).ainvoke("Check")
    assert seen == [("/v1/chat/completions", effort)]

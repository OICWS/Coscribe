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


def _responses_answer(body: dict[str, Any], text: str) -> http.Response:
    return http.Response(
        200,
        json={
            "id": "resp-test",
            "object": "response",
            "created_at": 0,
            "model": body["model"],
            "status": "completed",
            "output": [
                {
                    "id": "msg-test",
                    "type": "message",
                    "role": "assistant",
                    "status": "completed",
                    "content": [{"type": "output_text", "text": text, "annotations": []}],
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


# The maintainer's real-key matrix (#2065 Bug 406 follow-up on e6a699f8),
# plus the original Luna case, the documented Sol alias, and older-model controls.
_NO_ZERO = (
    "gpt-5.5",
    "gpt-5.6",
    "gpt-5.6-luna",
    "gpt-5.6-sol",
    "gpt-5.6-terra",
    "gpt-6-luna",
    "gpt-6-sol",
    "gpt-6-astra",
    "gpt-6.1-sol",
    "gpt-6.1-terra",
    "gpt-6.2-sol",
    "gpt-6.2-astra",
    "gpt-6.3-astra",
)
_ZERO = ("gpt-4o", "gpt-5.1", "gpt-5.2", "gpt-5.4", "gpt-5.4-mini", "unknown-model")


@pytest.mark.parametrize("job", ["review", "draft", "revise"])
@pytest.mark.parametrize(
    "name,temperature,force_chat",
    [
        *((name, None, False) for name in _NO_ZERO),
        *((name, 0, False) for name in _ZERO),
        ("gpt-6-luna-legacy", None, False),
        # The SDK's default profile for this model selects Responses and already
        # omits zero there; the Chat Completions path must respect the same policy.
        ("gpt-5.6-sol", None, True),
        ("gpt-5.6", None, True),
    ],
)
async def test_fixed_temperature_jobs_respect_the_native_model(
    monkeypatch: pytest.MonkeyPatch,
    name: str,
    temperature: int | None,
    job: str,
    force_chat: bool,
) -> None:
    seen = []

    def respond(request: http.Request) -> http.Response:
        body = json.loads(request.content)
        seen.append(body.get("temperature", "absent"))
        if force_chat:
            assert request.url.path == "/v1/chat/completions"
        if temperature is None and "temperature" in body:
            return _refused()
        reply = {
            "review": "<block>no</block>",
            "draft": json.dumps({"name": "Audit", "workflow": SAVED, "notes": []}),
            "revise": json.dumps({"workflow": SAVED, "changes": ["Updated search"]}),
        }[job]
        # The SDK selects Responses itself for some native model profiles.
        return (_responses_answer if request.url.path == "/v1/responses" else _answer)(body, reply)

    _intercept(monkeypatch, respond)
    model = resolve_chat_model(f"openai:{name}")
    if force_chat:
        model = model.model_copy(update={"use_responses_api": False})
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


@pytest.mark.parametrize("gateway", ["OPENAI_API_BASE", "OPENAI_BASE_URL", "custom"])
@pytest.mark.parametrize("name", ["gpt-6.2-sol", "gpt-5.6"])
async def test_fixed_temperature_gateway_keeps_its_own_behavior(
    monkeypatch: pytest.MonkeyPatch, gateway: str, name: str
) -> None:
    seen = []

    def respond(request: http.Request) -> http.Response:
        body = json.loads(request.content)
        seen.append((request.url.host, body.get("temperature", "absent")))
        return _answer(body, "<block>no</block>")

    _intercept(monkeypatch, respond)
    url = "https://gateway.example.test/v1"
    if gateway == "custom":
        model = resolve_chat_model(
            f"gateway:{name}",
            {"gateway": {"base_url": url, "api_key": "fixture", "api_format": "chat_completions"}},
        )
    else:
        monkeypatch.setenv(gateway, url)
        model = resolve_chat_model(f"openai:{name}")
    verdict = await review_action(
        model,
        tool_name="Write",
        arguments={},
        risk="WRITE_LOCAL",
        folders=[],
        user_requests="Write a report",
    )
    assert verdict is not None and verdict.allow
    assert seen == [("gateway.example.test", 0)]


async def test_native_review_second_stage_still_blocks(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen = []

    def respond(request: http.Request) -> http.Response:
        body = json.loads(request.content)
        seen.append(body.get("temperature", "absent"))
        if "temperature" in body:
            return _refused()
        return _answer(
            body,
            "<block>yes</block>"
            if len(seen) == 1
            else '{"decision":"block","reason":"Not authorized"}',
        )

    _intercept(monkeypatch, respond)
    verdict = await review_action(
        resolve_chat_model("openai:gpt-6.2-sol"),
        tool_name="Write",
        arguments={},
        risk="WRITE_LOCAL",
        folders=[],
        user_requests="Do not write",
    )
    assert verdict is not None and not verdict.allow and not verdict.ask
    assert seen == ["absent", "absent"]


async def test_native_zero_temperature_reasoning_tools_keep_responses(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from coscribe.web.routes.settings.provider_checks import _TOOL

    seen = []

    def respond(request: http.Request) -> http.Response:
        body = json.loads(request.content)
        seen.append(request.url.path)
        assert request.url.path == "/v1/responses"
        assert body["reasoning"]["effort"] == "xhigh" and body["store"] is False
        if "temperature" in body:
            return _refused()
        return _responses_stream(body)

    _intercept(monkeypatch, respond)
    model_id = "openai:gpt-5.5"
    model, _, _ = for_conversation(resolve_chat_model(model_id), "thread", "extra", model_id)
    model = model.model_copy(update={"temperature": 0})
    chunks = [chunk async for chunk in model.bind_tools([_TOOL]).astream("Check")]
    assert seen == ["/v1/responses"]
    assert any(call["name"] == "connection_check" for chunk in chunks for call in chunk.tool_calls)


@pytest.mark.parametrize(
    "cut", ["text", "arguments", "arguments_done", "complete_text", "complete_tool"]
)
async def test_responses_eof_is_not_a_completed_graph_reply(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, cut: str
) -> None:
    from langchain_core.exceptions import IncompleteStreamError
    from langchain_core.messages import HumanMessage, ToolMessage

    from coscribe.runtime_lg import build_langgraph_agent, extract_text

    fixture = tmp_path / "report.txt"
    original = b"one\ntwo\nthree\nfour\nfive\n"
    fixture.write_bytes(original)
    writes: list[str] = []
    requests: list[dict[str, Any]] = []

    async def record_fixture(content: str) -> str:
        """Write only the synthetic regression fixture."""
        writes.append(content)
        fixture.write_bytes(content.encode("utf-8"))
        return "written"

    def respond(request: http.Request) -> http.Response:
        assert request.url.path == "/v1/responses"
        body = json.loads(request.content)
        requests.append(body)
        terminal = {
            "type": "response.completed",
            "response": {
                "id": f"resp_{len(requests)}",
                "model": body["model"],
                "status": "completed",
                "output": [],
            },
        }
        tool_result = any(i.get("type") == "function_call_output" for i in body["input"])
        if tool_result or cut in ("text", "complete_text"):
            events = [
                {
                    "type": "response.output_text.delta",
                    "item_id": "msg_test",
                    "output_index": 0,
                    "content_index": 0,
                    "delta": "Finished answer",
                    "logprobs": [],
                }
            ]
            if tool_result or cut == "complete_text":
                events.append(terminal)
        else:
            args = json.dumps({"content": "one\ntwo\nthree"})
            partial = args[:-1] if cut == "arguments" else args
            events = [
                {
                    "type": "response.output_item.added",
                    "output_index": 0,
                    "item": {
                        "type": "function_call",
                        "id": "fc_test",
                        "call_id": "call_test",
                        "name": "record_fixture",
                        "arguments": "",
                    },
                },
                {
                    "type": "response.function_call_arguments.delta",
                    "item_id": "fc_test",
                    "output_index": 0,
                    "delta": partial,
                },
            ]
            if cut in ("arguments_done", "complete_tool"):
                events.append(
                    {
                        "type": "response.function_call_arguments.done",
                        "item_id": "fc_test",
                        "output_index": 0,
                        "arguments": args,
                    }
                )
            if cut == "complete_tool":
                events.append(terminal)
        return http.Response(
            200,
            headers={"content-type": "text/event-stream"},
            text="".join(f"data: {json.dumps(e)}\n\n" for e in events),
        )

    _intercept(monkeypatch, respond)
    model = resolve_chat_model(
        "gateway:synthetic",
        {
            "gateway": {
                "base_url": "https://gateway.example.test/v1",
                "api_key": "fixture",
                "api_format": "responses",
            },
        },
    )
    graph = build_langgraph_agent(model, [record_fixture], "Complete the synthetic request.")
    config = {"configurable": {"thread_id": "synthetic-eof"}}

    async def run() -> None:
        async for _ in graph.astream(
            {"messages": [HumanMessage(content="Synthetic request")]},
            config=config,
            stream_mode=["messages", "updates"],
            durability="sync",
        ):
            pass

    if cut.startswith("complete_"):
        await run()
    else:
        with pytest.raises(IncompleteStreamError):
            await run()
    history = (await graph.aget_state(config)).values["messages"]
    assert sum(isinstance(m, HumanMessage) for m in history) == 1
    if cut == "complete_tool":
        assert writes == ["one\ntwo\nthree"]
        assert fixture.read_bytes() == b"one\ntwo\nthree"
        assert sum(isinstance(m, ToolMessage) for m in history) == 1
        assert len(requests) == 2
    else:
        assert writes == [] and fixture.read_bytes() == original
        assert len(requests) == 1
    if cut.startswith("complete_"):
        assert extract_text(history[-1].content) == "Finished answer"
    else:
        assert not any(isinstance(m, ToolMessage) for m in history)


@pytest.mark.parametrize("cut", [1, 2])
async def test_responses_provider_probe_rejects_a_missing_reply_terminal(
    monkeypatch: pytest.MonkeyPatch, cut: int
) -> None:
    from coscribe.web.routes.settings.provider_checks import check_provider_connection

    seen = []

    def respond(request: http.Request) -> http.Response:
        assert request.url.path == "/v1/responses"
        body = json.loads(request.content)
        seen.append(body)
        complete = _responses_stream(body)
        if len(seen) != cut:
            return complete
        # A gateway supplying only Chat Completions [DONE] after a Responses
        # delta has not supplied a complete Responses reply.
        first = complete.text.split("\n\n", 1)[0]
        return http.Response(
            200,
            headers={"content-type": "text/event-stream"},
            text=f"{first}\n\ndata: [DONE]\n\n",
        )

    _intercept(monkeypatch, respond)
    error = await check_provider_connection(
        {
            "base_url": "https://gateway.example.test/v1",
            "api_key": "fixture",
            "api_format": "responses",
        },
        "test-model",
    )
    stage = "connection" if cut == 1 else "tool result"
    assert error == (
        f"The provider ended the reply early during the {stage}. Check the API format and model ID."
    )
    assert len(seen) == cut

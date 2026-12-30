"""Real model adapter terminal evidence through an in-process scripted HTTP transport."""

import json
from typing import Any

import httpx2 as http
import pytest
from langchain_core.exceptions import IncompleteStreamError

from coscribe.runtime_lg import extract_text
from coscribe.runtime_lg.providers import resolve_chat_model
from coscribe.web.routes.settings.provider_checks import _TOOL
from tests.test_openai_request_options import _intercept


def _sse(events: list[dict[str, Any]], *, done: bool = False) -> http.Response:
    data = "".join(f"data: {json.dumps(event)}\n\n" for event in events)
    if done:
        data += "data: [DONE]\n\n"
    return http.Response(200, headers={"content-type": "text/event-stream"}, text=data)


async def _collect(model: Any) -> list[Any]:
    return [
        chunk async for chunk in model.bind_tools([_TOOL]).astream("Check the synthetic reply.")
    ]


def _responses_events(body: dict[str, Any], scenario: str) -> list[dict[str, Any]]:
    if scenario.startswith("text"):
        event = {
            "type": "response.output_text.delta",
            "item_id": "msg_test",
            "output_index": 0,
            "content_index": 0,
            "delta": "synthetic complete text",
            "logprobs": [],
        }
        events = [event]
        item = {
            "id": "msg_test",
            "type": "message",
            "role": "assistant",
            "status": "completed",
            "content": [{"type": "output_text", "text": event["delta"], "annotations": []}],
        }
    else:
        item = {
            "type": "function_call",
            "id": "fc_test",
            "call_id": "call_test",
            "name": "connection_check",
            "arguments": "{}",
        }
        events = [
            {
                "type": "response.output_item.added",
                "output_index": 0,
                "item": {**item, "arguments": ""},
            },
            {
                "type": "response.function_call_arguments.delta",
                "item_id": "fc_test",
                "output_index": 0,
                "delta": "{" if scenario == "arguments_cut" else "{}",
            },
        ]
        if scenario in ("arguments_done", "tool_complete"):
            events.append(
                {
                    "type": "response.function_call_arguments.done",
                    "item_id": "fc_test",
                    "output_index": 0,
                    "arguments": "{}",
                }
            )
        item["status"] = "completed"
    if scenario.endswith("complete"):
        events.append(
            {
                "type": "response.completed",
                "response": {
                    "id": "resp_test",
                    "object": "response",
                    "created_at": 0,
                    "model": body["model"],
                    "status": "completed",
                    "output": [item],
                },
            }
        )
    return events


@pytest.mark.parametrize("connection", ["native", "native_gateway", "custom_auto"])
@pytest.mark.parametrize(
    "scenario", ["text_cut", "arguments_cut", "arguments_done", "text_complete", "tool_complete"]
)
async def test_responses_routed_model_requires_the_reply_terminal(
    monkeypatch: pytest.MonkeyPatch,
    connection: str,
    scenario: str,
) -> None:
    calls: list[str] = []

    def respond(request: http.Request) -> http.Response:
        calls.append(request.url.path)
        assert request.url.path == "/v1/responses"
        body = json.loads(request.content)
        assert body["stream"] is True and body.get("tools")
        return _sse(_responses_events(body, scenario))

    _intercept(monkeypatch, respond)
    if connection == "custom_auto":
        # The missing explicit format allows the existing model profile / bound
        # tools to choose Responses. This is not a forced test-only endpoint.
        model = resolve_chat_model(
            "gateway:gpt-6.2-sol",
            {
                "gateway": {
                    "base_url": "https://gateway.example.test/v1",
                    "api_key": "fixture",
                }
            },
        )
    else:
        if connection == "native_gateway":
            monkeypatch.setenv("OPENAI_BASE_URL", "https://gateway.example.test/v1")
        # Locked adapter chooses Responses for gpt-6-family with tools.
        model = resolve_chat_model("openai:gpt-6.2-sol")
    if scenario.endswith("complete"):
        chunks = await _collect(model)
        if scenario == "tool_complete":
            assert any(
                c["name"] == "connection_check" for chunk in chunks for c in chunk.tool_calls
            )
        else:
            assert any("synthetic complete text" in extract_text(chunk.content) for chunk in chunks)
    else:
        with pytest.raises(IncompleteStreamError):
            await _collect(model)
    assert calls == ["/v1/responses"]


_CHAT_CASES = [
    (connection, scenario)
    for connection in ("native", "native_gateway", "custom_chat", "azure")
    for scenario in ("text_cut", "arguments_cut", "finish", "done_only")
    if connection != "native" or scenario != "done_only"
]


@pytest.mark.parametrize(("connection", "scenario"), _CHAT_CASES)
async def test_chat_completions_terminal_behavior_remains_compatible(
    monkeypatch: pytest.MonkeyPatch,
    connection: str,
    scenario: str,
) -> None:
    calls: list[str] = []

    def respond(request: http.Request) -> http.Response:
        calls.append(request.url.path)
        assert request.url.path.endswith("/chat/completions")
        body = json.loads(request.content)
        assert body["stream"] is True and body.get("tools")
        delta: dict[str, Any] = {"role": "assistant"}
        if scenario == "arguments_cut":
            delta["tool_calls"] = [
                {
                    "index": 0,
                    "id": "call_test",
                    "type": "function",
                    "function": {"name": "connection_check", "arguments": "{"},
                }
            ]
        else:
            delta["content"] = "complete synthetic text"
        events = [
            {
                "id": "chatcmpl_test",
                "choices": [{"index": 0, "delta": delta}],
            }
        ]
        if scenario == "finish":
            events.append(
                {
                    "id": "chatcmpl_test",
                    "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
                }
            )
        return _sse(events, done=scenario == "done_only")

    _intercept(monkeypatch, respond)
    if connection in ("native", "native_gateway"):
        if connection == "native_gateway":
            monkeypatch.setenv("OPENAI_BASE_URL", "https://gateway.example.test/v1")
        model = resolve_chat_model("openai:gpt-5.4")
    else:
        config = {"base_url": "https://gateway.example.test/v1", "api_key": "fixture"}
        if connection == "azure":
            config.update(
                base_url="https://azure.example.test", api_format="azure", api_version="2024-10-21"
            )
        else:
            config["api_format"] = "chat_completions"
        model = resolve_chat_model("gateway:synthetic", {"gateway": config})
    if scenario.endswith("cut"):
        with pytest.raises(IncompleteStreamError):
            await _collect(model)
    else:
        chunks = await _collect(model)
        assert any("complete synthetic text" in extract_text(chunk.content) for chunk in chunks)
    assert len(calls) == 1


def _anthropic_events(scenario: str) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = [
        {
            "type": "message_start",
            "message": {
                "id": "msg_test",
                "type": "message",
                "role": "assistant",
                "model": "claude-sonnet-4-5",
                "content": [],
                "stop_reason": None,
                "stop_sequence": None,
                "usage": {"input_tokens": 1, "output_tokens": 0},
            },
        }
    ]
    if scenario.startswith("text"):
        block = {"type": "text", "text": ""}
        delta = {"type": "text_delta", "text": "complete synthetic text"}
        reason = "end_turn"
    else:
        block = {"type": "tool_use", "id": "toolu_test", "name": "connection_check", "input": {}}
        delta = {
            "type": "input_json_delta",
            "partial_json": "{" if scenario == "arguments_cut" else "{}",
        }
        reason = "tool_use"
    events.extend(
        [
            {"type": "content_block_start", "index": 0, "content_block": block},
            {"type": "content_block_delta", "index": 0, "delta": delta},
        ]
    )
    if scenario not in ("text_cut", "arguments_cut"):
        events.append({"type": "content_block_stop", "index": 0})
    if scenario.endswith("complete"):
        events.extend(
            [
                {
                    "type": "message_delta",
                    "delta": {"stop_reason": reason, "stop_sequence": None},
                    "usage": {"output_tokens": 1},
                },
                {"type": "message_stop"},
            ]
        )
    return events


@pytest.mark.parametrize("connection", ["native", "gateway"])
@pytest.mark.parametrize(
    "scenario", ["text_cut", "arguments_cut", "arguments_done", "text_complete", "tool_complete"]
)
async def test_anthropic_final_block_is_not_a_final_message(
    monkeypatch: pytest.MonkeyPatch,
    connection: str,
    scenario: str,
) -> None:
    requests: list[str] = []

    def respond(request: http.Request) -> http.Response:
        requests.append(request.url.path)
        assert request.url.path.endswith("/v1/messages")
        assert json.loads(request.content)["stream"] is True
        events = _anthropic_events(scenario)
        return http.Response(
            200,
            headers={"content-type": "text/event-stream"},
            text="".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events),
        )

    monkeypatch.setenv("ANTHROPIC_API_KEY", "fixture")
    for key in ("ANTHROPIC_API_URL", "ANTHROPIC_BASE_URL"):
        monkeypatch.delenv(key, raising=False)
    if connection == "gateway":
        monkeypatch.setenv("ANTHROPIC_BASE_URL", "https://gateway.example.test")
    transport = http.MockTransport(respond)
    monkeypatch.setattr(http.AsyncClient, "_transport_for_url", lambda *_: transport)
    model = resolve_chat_model("anthropic:claude-sonnet-4-5")
    if scenario.endswith("complete"):
        chunks = await _collect(model)
        if scenario == "tool_complete":
            assert any(
                c["name"] == "connection_check" for chunk in chunks for c in chunk.tool_calls
            )
        else:
            assert any("complete synthetic text" in extract_text(chunk.content) for chunk in chunks)
    else:
        with pytest.raises(IncompleteStreamError):
            await _collect(model)
    assert len(requests) == 1


def _gemini_adapter(monkeypatch: pytest.MonkeyPatch) -> Any:
    # Explicit synthetic Developer API setup; no actual account/ADC/Vertex.
    for key in (
        "GOOGLE_GENAI_USE_VERTEXAI",
        "GOOGLE_APPLICATION_CREDENTIALS",
        "GOOGLE_CLOUD_PROJECT",
        "GOOGLE_CLOUD_LOCATION",
    ):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("GOOGLE_API_KEY", "fixture")
    monkeypatch.setenv("GEMINI_API_KEY", "fixture")
    return resolve_chat_model("gemini:gemini-2.5-flash")


def _gemini_response(part: Any = None, finish: Any = None) -> Any:
    from google.genai import types

    content = types.Content(role="model", parts=[part]) if part is not None else None
    return types.GenerateContentResponse(
        model_version="gemini-2.5-flash",
        candidates=[types.Candidate(index=0, content=content, finish_reason=finish)],
    )


@pytest.mark.parametrize(
    "scenario", ["text_cut", "tool_cut", "partial_arguments_cut", "text_complete", "tool_complete"]
)
async def test_gemini_requires_a_candidate_finish_signal(
    monkeypatch: pytest.MonkeyPatch,
    scenario: str,
) -> None:
    from google.genai import types
    from langchain_core.exceptions import IncompleteStreamError

    adapter = _gemini_adapter(monkeypatch)
    requests: list[str] = []

    async def generate_content_stream(self, *, model, contents, config=None):
        requests.append(model)
        assert model.removeprefix("models/") == "gemini-2.5-flash"
        assert contents
        assert config.get("tools") if isinstance(config, dict) else config.tools

        async def responses():
            if scenario.startswith("text"):
                part = types.Part(text="synthetic complete text")
            else:
                call = {"id": "call_test", "name": "connection_check", "args": {}}
                if scenario == "partial_arguments_cut":
                    call.update(
                        partial_args=[
                            types.PartialArg(
                                json_path="$.content", string_value="cut", will_continue=True
                            )
                        ],
                        will_continue=True,
                    )
                part = types.Part(function_call=types.FunctionCall(**call))
            yield _gemini_response(part)
            if scenario.endswith("complete"):
                # The final candidate may carry the finish reason without a new content part.
                yield _gemini_response(finish=types.FinishReason.STOP)

        return responses()

    # Adapter awaits this real SDK method before iterating it; patch only
    # its class method, so any recreated SDK resource gets the same stub.
    monkeypatch.setattr(
        type(adapter.async_client.models), "generate_content_stream", generate_content_stream
    )
    if scenario.endswith("complete"):
        chunks = await _collect(adapter)
        assert any(chunk.response_metadata.get("finish_reason") == "STOP" for chunk in chunks)
        if scenario == "tool_complete":
            assert any(
                c["name"] == "connection_check" for chunk in chunks for c in chunk.tool_calls
            )
        else:
            assert any("synthetic complete text" in extract_text(chunk.content) for chunk in chunks)
    else:
        with pytest.raises(IncompleteStreamError):
            await _collect(adapter)
    assert len(requests) == 1


@pytest.mark.parametrize(
    "reason", ["MAX_TOKENS", "MALFORMED_FUNCTION_CALL", "SAFETY", "FINISH_REASON_UNSPECIFIED"]
)
async def test_gemini_explicit_incomplete_or_malformed_tool_result_is_not_executed(
    tmp_path,
    monkeypatch: pytest.MonkeyPatch,
    reason: str,
) -> None:
    from google.genai import types
    from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

    from coscribe.runtime_lg import build_langgraph_agent
    from coscribe.runtime_lg.model_recovery import ModelReplyIncomplete

    adapter = _gemini_adapter(monkeypatch)
    path = tmp_path / "fixture.txt"
    original = b"original"
    path.write_bytes(original)
    writes = []
    requests = []

    async def record_fixture(content: str) -> str:
        """Edit only a synthetic fixture."""
        writes.append(content)
        path.write_bytes(content.encode("utf-8"))
        return "written"

    async def generate_content_stream(self, *, model, contents, config=None):
        assert model.removeprefix("models/") == "gemini-2.5-flash"
        requests.append(contents)
        number = len(requests)

        async def responses():
            if number == 1:
                # A model can emit a parseably shaped call but end with an explicit
                # non-success finish reason. It is not safe to dispatch that call.
                part = types.Part(
                    function_call=types.FunctionCall(
                        id="call_test",
                        name="record_fixture",
                        args={"content": "synthetic partial"},
                    )
                )
                yield _gemini_response(part, finish=types.FinishReason[reason])
            else:
                # Make an incorrect old dispatch finite rather than looping.
                yield _gemini_response(
                    types.Part(text="unexpected final"), finish=types.FinishReason.STOP
                )

        return responses()

    monkeypatch.setattr(
        type(adapter.async_client.models), "generate_content_stream", generate_content_stream
    )
    graph = build_langgraph_agent(
        adapter, [record_fixture], "Complete the synthetic request.", recover_model_stream=True
    )
    config = {"configurable": {"thread_id": "gemini-explicit-terminal"}}
    with pytest.raises(ModelReplyIncomplete) as failure:
        async for _ in graph.astream(
            {"messages": [HumanMessage(content="Synthetic request")]},
            config=config,
            stream_mode=["messages", "updates"],
            durability="sync",
        ):
            pass
    assert (
        failure.value.reply_failure
        == {
            "MAX_TOKENS": "length",
            "MALFORMED_FUNCTION_CALL": "invalid_tool_call",
            "SAFETY": "content_filter",
            "FINISH_REASON_UNSPECIFIED": "incomplete",
        }[reason]
    )
    history = (await graph.aget_state(config)).values["messages"]
    assert sum(isinstance(m, HumanMessage) for m in history) == 1
    assert not any(isinstance(m, (AIMessage, ToolMessage)) for m in history)
    assert len(requests) == 1
    assert writes == [] and path.read_bytes() == original


def test_documented_gemini_finish_reasons_do_not_invent_success() -> None:
    from google.genai.types import FinishReason
    from langchain_core.messages import AIMessage

    from coscribe.runtime_lg.model_recovery import _explicit_incomplete

    for reason in FinishReason:
        reply = AIMessage(content="", response_metadata={"finish_reason": reason.name})
        found = _explicit_incomplete(reply, gemini=True)
        if reason is FinishReason.STOP:
            assert found is None
        else:
            assert found is not None, reason


def test_non_gemini_raw_max_tokens_is_not_mapped() -> None:
    from langchain_core.messages import AIMessage

    from coscribe.runtime_lg.model_recovery import _explicit_incomplete

    reply = AIMessage(content="", response_metadata={"finish_reason": "MAX_TOKENS"})
    assert _explicit_incomplete(reply, gemini=False) is None

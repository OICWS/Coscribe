"""Recover a stopped Chat Completions reply with unexplained output accounting."""

import json
from typing import Any

import httpx2 as http
import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.types import Command

from coscribe.runtime_lg import build_langgraph_agent, model_recovery
from coscribe.runtime_lg.model_recovery import ModelAttempt, ModelReplyInterrupted
from coscribe.runtime_lg.providers import resolve_chat_model
from coscribe.runtime_lg.tool_deferral import _latest_search_names
from tests.test_openai_request_options import _intercept


def _reply(
    body: dict[str, Any],
    text: str = "",
    *,
    output: int | None = 17,
    reasoning: int | None = 10,
    extra_details: dict[str, int] | None = None,
    call: tuple[str, dict[str, Any], str] | None = None,
) -> http.Response:
    message: dict[str, Any] = {"role": "assistant", "content": text}
    if call:
        name, args, key = call
        message["tool_calls"] = [
            {
                "id": key,
                "type": "function",
                "function": {"name": name, "arguments": json.dumps(args)},
            }
        ]
    finish = "tool_calls" if call else "stop"
    usage = (
        None
        if output is None
        else {
            "prompt_tokens": 100,
            "completion_tokens": output,
            "total_tokens": 100 + output,
        }
    )
    if usage is not None and reasoning is not None:
        usage["completion_tokens_details"] = {
            "reasoning_tokens": reasoning,
            **(extra_details or {}),
        }
    base = {"id": "fixture", "model": body["model"], "created": 1}
    if not body.get("stream"):
        return http.Response(
            200,
            json={
                **base,
                "object": "chat.completion",
                "choices": [{"index": 0, "message": message, "finish_reason": finish}],
                "usage": usage,
            },
        )
    if call:
        message["tool_calls"][0]["index"] = 0
    base["object"] = "chat.completion.chunk"
    frames = [
        {**base, "choices": [{"index": 0, "delta": message, "finish_reason": None}]},
        {**base, "choices": [{"index": 0, "delta": {}, "finish_reason": finish}]},
    ]
    if usage is not None:
        frames.append({**base, "choices": [], "usage": usage})
    data = "".join(f"data: {json.dumps(frame)}\n\n" for frame in frames)
    return http.Response(
        200, text=data + "data: [DONE]\n\n", headers={"Content-Type": "text/event-stream"}
    )


def _model():
    return resolve_chat_model(
        "fixture:model",
        {
            "fixture": {
                "base_url": "https://fixture.example.test/v1",
                "api_key": "synthetic",
                "api_format": "chat_completions",
                "header:x-fixture-session": "{session_id}",
            }
        },
    )


def _names(body):
    return {tool["function"]["name"] for tool in body.get("tools", [])}


@pytest.mark.parametrize("opening", ["", "I'll make that edit."])
@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("strategy", ["declaration", "replay", "exhausted"])
async def test_lost_output_after_search(monkeypatch, tmp_path, opening, stream, strategy):
    requests, sessions, writes, markers = [], [], [], []
    fixture = tmp_path / "fixture.txt"

    async def record_prior(content: str) -> str:
        """Write the previous synthetic result."""
        writes.append(content)
        fixture.write_text(content)
        return "recorded"

    async def record_alpha(content: str) -> str:
        """Write the requested synthetic result."""
        writes.append(content)
        fixture.write_text(content)
        return "recorded"

    async def record_beta() -> str:
        """A different synthetic tool."""
        return "unused"

    if strategy == "replay":
        monkeypatch.setattr(
            model_recovery, "retry_with_found_tools", lambda request: request, raising=False
        )

    def respond(request):
        body = json.loads(request.content)
        requests.append(body)
        sessions.append(request.headers.get("x-fixture-session"))
        stage = len(requests)
        if stage == 1:
            return _reply(body, call=("record_prior", {"content": "earlier"}, "prior"))
        if stage == 2:
            return _reply(body, call=("ToolSearch", {"query": "record_alpha"}, "search"))
        if stage == 3 or (
            stage == 4 and (strategy != "declaration" or "record_alpha" not in _names(body))
        ):
            return _reply(body, opening, output=100, reasoning=19)
        if stage == 4:
            return _reply(body, call=("record_alpha", {"content": "new"}, "target"))
        assert stage == 5
        return _reply(body, "Done.")

    _intercept(monkeypatch, respond)
    graph = build_langgraph_agent(
        _model(),
        [record_prior, record_alpha, record_beta],
        "Work with the synthetic fixture.",
        defer_tools=True,
        core_tool_names={"record_prior"},
        extra_interrupt_tool_names={"record_alpha"},
        recover_model_stream=True,
    )
    config = {"configurable": {"thread_id": "fixture"}}

    async def run(data):
        if not stream:
            return await graph.ainvoke(data, config=config)
        async for mode, event in graph.astream(
            data, config=config, stream_mode=["messages", "custom", "updates"]
        ):
            if mode == "custom" and isinstance(event, ModelAttempt):
                markers.append(event)

    data = {"messages": [HumanMessage("Record two synthetic results.")]}
    if strategy == "declaration":
        await run(data)
        snapshot = await graph.aget_state(config)
        [pending] = [i for task in snapshot.tasks for i in task.interrupts]
        assert writes == ["earlier"]
        await run(Command(resume={pending.id: {"decisions": [{"type": "approve"}]}}))
        assert writes == ["earlier", "new"] and fixture.read_text() == "new"
        assert len(requests) == 5
        assert _names(requests[4]) == _names(requests[2])
    else:
        with pytest.raises(ModelReplyInterrupted, match="unfinished"):
            await run(data)
        assert writes == ["earlier"] and fixture.read_text() == "earlier"
        assert len(requests) == 4
    first, retry = requests[2:4]
    assert {k: v for k, v in first.items() if k != "tools"} == {
        k: v for k, v in retry.items() if k != "tools"
    }
    assert _names(retry) - _names(first) == (set() if strategy == "replay" else {"record_alpha"})
    assert len(set(sessions)) == 1 and sessions[0]
    assert bool(first.get("stream")) is stream
    if stream:
        resets = [m.key for m in markers if m.reset]
        assert len(resets) == (1 if strategy == "declaration" else 2)
        assert all(sum(m.key == key and not m.reset for m in markers) == 1 for key in resets)


@pytest.mark.parametrize(
    ("text", "output", "reasoning"),
    [
        ("Done.", 17, 10),
        ("完成了。", 17, 10),
        ("", 10, 10),
        ("Done.", 100, None),
        ("Done.", None, None),
        ("Done.", 10, 12),
    ],
)
async def test_short_or_unknown_output_does_not_retry(monkeypatch, text, output, reasoning):
    requests = []

    def respond(request):
        requests.append(json.loads(request.content))
        return _reply(requests[-1], text, output=output, reasoning=reasoning)

    _intercept(monkeypatch, respond)
    graph = build_langgraph_agent(_model(), [], "Reply.", recover_model_stream=True)
    await graph.ainvoke(
        {"messages": [HumanMessage("Reply to the synthetic request.")]},
        config={"configurable": {"thread_id": "short"}},
    )
    assert len(requests) == 1


async def test_lost_output_without_search_retries_exact_request(monkeypatch):
    requests = []

    def respond(request):
        body = json.loads(request.content)
        requests.append(body)
        if len(requests) == 1:
            return _reply(body, output=100, reasoning=19)
        return _reply(body, "Done.")

    _intercept(monkeypatch, respond)
    graph = build_langgraph_agent(_model(), [], "Reply.", recover_model_stream=True)
    await graph.ainvoke(
        {"messages": [HumanMessage("Reply to the synthetic request.")]},
        config={"configurable": {"thread_id": "no-search"}},
    )
    assert len(requests) == 2 and requests[0] == requests[1]


def test_retry_search_scope_tracks_latest_complete_search_in_current_turn():
    def search(key, name, *, full=True):
        result = (
            {"name": name, "description": "Synthetic", "parameters": {}}
            if full
            else {
                "name": name,
                "summary": "Synthetic",
            }
        )
        return [
            AIMessage(
                "",
                tool_calls=[
                    {
                        "id": key,
                        "name": "ToolSearch",
                        "args": {"query": name},
                    }
                ],
            ),
            ToolMessage(json.dumps([result]), tool_call_id=key, name="ToolSearch"),
        ]

    messages = [HumanMessage("First request"), *search("a", "alpha")]
    assert _latest_search_names(messages) == {"alpha"}
    messages.extend(search("b", "beta"))
    assert _latest_search_names(messages) == {"beta"}
    messages.extend(search("c", "gamma", full=False))
    assert _latest_search_names(messages) == set()
    messages.extend([HumanMessage("Next request")])
    assert _latest_search_names(messages) == set()


@pytest.mark.parametrize("stream", [False, True])
async def test_audio_accounting_is_not_a_lost_reply(monkeypatch, stream):
    requests = []

    def respond(request):
        body = json.loads(request.content)
        requests.append(body)
        return _reply(body, "Done.", output=100, reasoning=19, extra_details={"audio_tokens": 76})

    _intercept(monkeypatch, respond)
    graph = build_langgraph_agent(_model(), [], "Reply.", recover_model_stream=True)
    data = {"messages": [HumanMessage("Reply to the synthetic request.")]}
    config = {"configurable": {"thread_id": "audio-accounting"}}
    if stream:
        async for _ in graph.astream(data, config=config, stream_mode="messages"):
            pass
    else:
        await graph.ainvoke(data, config=config)
    assert len(requests) == 1 and bool(requests[0].get("stream")) is stream
    message = (await graph.aget_state(config)).values["messages"][-1]
    assert message.usage_metadata["output_token_details"]["audio"] == 76


async def test_stream_adapter_does_not_expose_prediction_token_details(monkeypatch):
    # Check the actual locked SDK's stream normalization, not invented fields
    # on an AIMessage. It retains audio/reasoning but not prediction details.
    def respond(request):
        body = json.loads(request.content)
        assert body.get("stream")
        return _reply(
            body,
            "Done.",
            output=100,
            reasoning=19,
            extra_details={
                "accepted_prediction_tokens": 4,
                "rejected_prediction_tokens": 72,
                "provider_extension_tokens": 1,
            },
        )

    _intercept(monkeypatch, respond)
    chunks = [chunk async for chunk in _model().astream([HumanMessage("Reply.")])]
    combined = chunks[0]
    for chunk in chunks[1:]:
        combined += chunk
    assert combined.usage_metadata["output_token_details"] == {"reasoning": 19}
    assert "completion_tokens_details" not in combined.response_metadata.get("token_usage", {})


async def test_nonstream_prediction_accounting_is_not_a_lost_reply(monkeypatch):
    requests = []

    def respond(request):
        body = json.loads(request.content)
        requests.append(body)
        return _reply(
            body,
            "Done.",
            output=100,
            reasoning=19,
            extra_details={
                "accepted_prediction_tokens": 4,
                "rejected_prediction_tokens": 72,
                "provider_extension_tokens": 1,
            },
        )

    _intercept(monkeypatch, respond)
    graph = build_langgraph_agent(_model(), [], "Reply.", recover_model_stream=True)
    result = await graph.ainvoke(
        {"messages": [HumanMessage("Reply to the synthetic request.")]},
        config={"configurable": {"thread_id": "prediction-accounting"}},
    )
    assert len(requests) == 1 and not requests[0].get("stream")
    raw_details = result["messages"][-1].response_metadata["token_usage"][
        "completion_tokens_details"
    ]
    assert raw_details["rejected_prediction_tokens"] == 72


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("exhausted", [False, True])
async def test_lost_final_reply_retains_completed_searched_tool(
    monkeypatch, tmp_path, stream, exhausted
):
    requests, writes, markers = [], [], []
    fixture = tmp_path / "saved.txt"

    async def record_alpha(content: str) -> str:
        """Write the synthetic result."""
        writes.append(content)
        fixture.write_text(content)
        return "recorded result"

    def respond(request):
        body = json.loads(request.content)
        requests.append(body)
        stage = len(requests)
        if stage == 1:
            return _reply(body, call=("ToolSearch", {"query": "record_alpha"}, "search"))
        if stage == 2:
            return _reply(
                body,
                call=(
                    "UseTool",
                    {"name": "record_alpha", "arguments": {"content": "saved result"}},
                    "target",
                ),
            )
        assert stage in (3, 4)
        # The real target is already complete before the lost final reply.
        assert writes == ["saved result"] and fixture.read_text() == "saved result"
        if stage == 3 or exhausted:
            return _reply(body, "I'll finish.", output=100, reasoning=19)
        return _reply(body, "Done.")

    _intercept(monkeypatch, respond)
    graph = build_langgraph_agent(
        _model(),
        [record_alpha],
        "Work with the synthetic fixture.",
        defer_tools=True,
        recover_model_stream=True,
    )
    config = {"configurable": {"thread_id": "completed-target"}}
    data = {"messages": [HumanMessage("Record the synthetic result.")]}

    async def run():
        if not stream:
            return await graph.ainvoke(data, config=config)
        async for mode, event in graph.astream(
            data, config=config, stream_mode=["messages", "custom", "updates"]
        ):
            if mode == "custom" and isinstance(event, ModelAttempt):
                markers.append(event)

    if exhausted:
        with pytest.raises(ModelReplyInterrupted, match="unfinished"):
            await run()
    else:
        await run()
    assert len(requests) == 4 and writes == ["saved result"]
    assert fixture.read_text() == "saved result"
    assert bool(requests[2].get("stream")) is stream
    assert _names(requests[3]) - _names(requests[2]) == {"record_alpha"}
    assert requests[2]["messages"] == requests[3]["messages"]
    messages = (await graph.aget_state(config)).values["messages"]
    [receipt] = [m for m in messages if isinstance(m, ToolMessage) and m.tool_call_id == "target"]
    assert receipt.name == "record_alpha" and receipt.content == "recorded result"
    if stream:
        assert sum(mark.reset for mark in markers) == (2 if exhausted else 1)

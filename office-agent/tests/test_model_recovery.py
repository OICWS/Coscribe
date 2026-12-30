import json
from pathlib import Path
from typing import Any

import httpx2 as http
import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from coscribe.runtime_lg import build_langgraph_agent, extract_text
from coscribe.runtime_lg.model_recovery import (
    ModelAttempt,
    ModelReplyIncomplete,
    ModelReplyInterrupted,
)
from coscribe.runtime_lg.providers import resolve_chat_model
from tests.test_openai_request_options import _intercept


def _terminal(body: dict[str, Any], number: int, status: str = "completed") -> dict[str, Any]:
    response = {
        "id": f"resp_{number}",
        "model": body["model"],
        "status": status,
        "output": [],
    }
    if status == "incomplete":
        response["incomplete_details"] = {"reason": "max_output_tokens"}
    return {"type": f"response.{status}", "response": response}


def _text(text: str) -> dict[str, Any]:
    return {
        "type": "response.output_text.delta",
        "item_id": "msg_test",
        "output_index": 0,
        "content_index": 0,
        "delta": text,
        "logprobs": [],
    }


def _tool_frames(*, closed: bool) -> list[dict[str, Any]]:
    args = json.dumps({"content": "updated synthetic file"})
    frames = [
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
            "delta": args if closed else args[:-1],
        },
    ]
    if closed:
        frames.append(
            {
                "type": "response.function_call_arguments.done",
                "item_id": "fc_test",
                "output_index": 0,
                "arguments": args,
            }
        )
    return frames


@pytest.mark.parametrize(
    "stage",
    [
        "text",
        "reasoning",
        "arguments",
        "arguments_done",
        "after_tool",
        "exhausted",
        "explicit_incomplete",
    ],
)
async def test_only_the_interrupted_model_invocation_is_retried(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, stage: str
) -> None:
    path = tmp_path / "fixture.txt"
    original = b"original"
    path.write_bytes(original)
    writes: list[str] = []
    requests: list[dict[str, Any]] = []
    markers: list[ModelAttempt] = []

    async def record_fixture(content: str) -> str:
        """Edit only the synthetic regression fixture."""
        writes.append(content)
        path.write_bytes(content.encode("utf-8"))
        return "written"

    def respond(request: http.Request) -> http.Response:
        assert request.url.path == "/v1/responses"
        body = json.loads(request.content)
        requests.append(body)
        number = len(requests)
        end = _terminal(body, number)
        if stage == "after_tool" and number == 1:
            events = [*_tool_frames(closed=True), end]
        elif stage == "after_tool" and number == 2:
            assert any(i.get("type") == "function_call_output" for i in body["input"])
            events = [_text("discarded partial")]
        elif stage == "after_tool" and number == 3:
            assert any(i.get("type") == "function_call_output" for i in body["input"])
            events = [_text("complete final"), end]
        elif stage in ("arguments", "arguments_done") and number == 1:
            events = _tool_frames(closed=stage == "arguments_done")
        elif stage == "reasoning" and number == 1:
            events = [
                {
                    "type": "response.reasoning_summary_text.delta",
                    "item_id": "rs_test",
                    "output_index": 0,
                    "summary_index": 0,
                    "delta": "discarded reasoning",
                }
            ]
        elif stage == "explicit_incomplete" and number == 1:
            events = [*_tool_frames(closed=True), _terminal(body, number, "incomplete")]
        elif stage == "exhausted" or number == 1:
            events = [_text("discarded partial")]
        else:
            events = [_text("complete final"), end]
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
            }
        },
    )
    graph = build_langgraph_agent(
        model,
        [record_fixture],
        "Complete the synthetic request.",
        recover_model_stream=True,
    )
    config = {"configurable": {"thread_id": "synthetic-retry"}}

    async def run() -> None:
        async for mode, chunk in graph.astream(
            {"messages": [HumanMessage(content="Synthetic request")]},
            config=config,
            stream_mode=["messages", "updates", "custom"],
            durability="sync",
        ):
            if mode == "custom" and isinstance(chunk, ModelAttempt):
                markers.append(chunk)

    if stage == "exhausted":
        with pytest.raises(ModelReplyInterrupted):
            await run()
    elif stage == "explicit_incomplete":
        with pytest.raises(ModelReplyIncomplete, match="output limit"):
            await run()
    else:
        await run()
    history = (await graph.aget_state(config)).values["messages"]
    assert sum(isinstance(m, HumanMessage) for m in history) == 1
    if stage == "after_tool":
        assert writes == ["updated synthetic file"]
        assert path.read_bytes() == b"updated synthetic file"
        results = [m for m in history if isinstance(m, ToolMessage)]
        assert len(results) == 1 and results[0].content == "written"
        assert len(requests) == 3
    else:
        assert writes == [] and path.read_bytes() == original
        assert not any(isinstance(m, ToolMessage) for m in history)
        assert len(requests) == (1 if stage == "explicit_incomplete" else 2)
    if stage in ("exhausted", "explicit_incomplete"):
        assert not any(isinstance(m, AIMessage) for m in history)
    else:
        assert extract_text(history[-1].content) == "complete final"
    started = [m.key for m in markers if not m.reset]
    reset = [m.key for m in markers if m.reset]
    assert len(started) == len(set(started))
    assert set(reset) <= set(started)
    if stage == "after_tool":
        assert len(started) == 3 and reset == [started[1]]
    elif stage == "exhausted":
        assert len(started) == 2 and reset == started
    elif stage == "explicit_incomplete":
        assert len(started) == 1 and reset == started
    else:
        assert len(started) == 2 and reset == [started[0]]


async def test_failed_followup_keeps_previous_narration_and_only_one_plan_tool(
    tmp_path: Path,
) -> None:
    from collections import defaultdict
    from types import SimpleNamespace

    from langchain_core.exceptions import IncompleteStreamError
    from langchain_core.messages import AIMessageChunk
    from langchain_core.outputs import ChatGenerationChunk

    from coscribe.conversation.turn_stream import TurnStreamer
    from coscribe.runtime_lg import chat_turn
    from tests.test_turn_checks import task_update
    from tests.web.helpers import FakeToolCallingChatModel

    class Model(FakeToolCallingChatModel):
        async def _astream(self, messages, *args, **kwargs):
            self.received.append(list(messages))
            number = len(self.received)
            if number == 1:
                yield ChatGenerationChunk(
                    message=AIMessageChunk(
                        content="",
                        tool_call_chunks=[
                            {
                                "type": "tool_call_chunk",
                                "name": "TaskUpdate",
                                "args": json.dumps({"task_id": "1", "status": "completed"}),
                                "id": "plan-one",
                                "index": 0,
                            }
                        ],
                    )
                )
                return
            text = {2: "Done.", 3: "discarded", 4: "Still done."}[number]
            yield ChatGenerationChunk(message=AIMessageChunk(content=text, id=f"reply-{number}"))
            if number == 3:
                raise IncompleteStreamError()

    class Socket:
        def __init__(self) -> None:
            self.sent = []

        async def send_json(self, event):
            self.sent.append(event)

    async def noop(*args, **kwargs):
        pass

    model = Model(responses=[])
    graph = build_langgraph_agent(
        model,
        [task_update],
        "Complete the synthetic plan.",
        open_tasks=lambda: "Open tasks:\n- [pending] 2: Write the memo",
        recover_model_stream=True,
    )
    config = {"configurable": {"thread_id": "two-narrations"}}
    host = SimpleNamespace(
        lg_agent=graph,
        config=config,
        thread_id="two-narrations",
        _gated_tool_risks={},
        _pending_tool_args=defaultdict(list),
        _last_usage_metadata=None,
        _stop_requested=False,
        plan_mode=True,
        _run_post_tool_use_hooks=noop,
        _send_tool_started=noop,
    )
    socket = Socket()
    reply = await TurnStreamer(host).stream_turn(
        chat_turn.ChatInput("Complete synthetic plan", False, tmp_path), socket
    )
    assert reply == "Done.\n\nStill done."
    assert len(model.received) == 4
    history = (await graph.aget_state(config)).values["messages"]
    assert sum(isinstance(m, ToolMessage) for m in history) == 1
    deltas = [e for e in socket.sent if e["type"] == "agent_delta"]
    assert [e["text"] for e in deltas] == ["Done.", "\n\n", "discarded", "", "\n\n", "Still done."]
    assert deltas[3]["reset"] is True
    assert deltas[3]["attempt_id"] == deltas[1]["attempt_id"] == deltas[2]["attempt_id"]
    assert deltas[0]["attempt_id"] != deltas[3]["attempt_id"] != deltas[4]["attempt_id"]
    results = [e for e in socket.sent if e["type"] == "tool_result"]
    assert len(results) == 1


async def test_lost_effect_receipt_does_not_enter_model_retry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import sqlite3
    from contextlib import closing
    from types import SimpleNamespace

    from langgraph.types import Command

    from coscribe.runtime import tool_metadata
    from coscribe.runtime.effects import Effect
    from coscribe.runtime_lg.effects import RecordedEffects, ToolResultUncertain
    from tests.web.helpers import FakeToolCallingChatModel, _tool_call

    state_dir = tmp_path / "effects"
    fixture = tmp_path / "fixture.txt"
    fixture.write_bytes(b"original")
    writes: list[str] = []

    async def record_fixture(content: str) -> str:
        """Write the one synthetic fixture."""
        writes.append(content)
        fixture.write_bytes(content.encode("utf-8"))
        return "written"

    tool_metadata(record_fixture, name="FixtureWrite", risk_category="WRITE_LOCAL")
    model = FakeToolCallingChatModel(
        responses=[
            AIMessage(
                "",
                tool_calls=[
                    _tool_call("write-one", "FixtureWrite", {"content": "synthetic effect"})
                ],
            ),
            AIMessage("unexpected second model call"),
        ]
    )
    graph = build_langgraph_agent(
        model,
        [record_fixture],
        "Use the synthetic fixture.",
        effect_state=state_dir,
        recover_model_stream=True,
    )
    config = {"configurable": {"thread_id": "uncertain-receipt"}}

    async def run(data: Any) -> None:
        async for _ in graph.astream(
            data, config=config, stream_mode=["messages", "updates", "custom"], durability="sync"
        ):
            pass

    await run({"messages": [HumanMessage(content="Edit synthetic fixture")]})
    snapshot = await graph.aget_state(config)
    [pending] = [i for task in snapshot.tasks for i in task.interrupts]
    assert writes == [] and fixture.read_bytes() == b"original"

    def lose_receipt(self, result):
        raise OSError("synthetic failure before durable effect receipt")

    monkeypatch.setattr(Effect, "complete", lose_receipt)
    with pytest.raises(ToolResultUncertain, match="Verify the outcome") as failure:
        await run(Command(resume={pending.id: {"decisions": [{"type": "approve"}]}}))
    assert isinstance(failure.value.__cause__, OSError)
    assert "before durable effect receipt" in str(failure.value.__cause__)
    assert writes == ["synthetic effect"]
    assert fixture.read_bytes() == b"synthetic effect"
    assert len(model.received) == 1
    with closing(sqlite3.connect(state_dir / "effects.sqlite")) as db:
        [(identity, result)] = db.execute("SELECT id, result FROM effects").fetchall()
    assert result is None
    receipt = Effect(state_dir / "effects.sqlite", identity, False, result)
    calls = [
        c for m in snapshot.values["messages"] if isinstance(m, AIMessage) for c in m.tool_calls
    ]
    [call] = calls
    replay = RecordedEffects._replay(SimpleNamespace(tool_call=call), receipt)
    assert replay.status == "error" and "may already have happened" in str(replay.content)
    assert writes == ["synthetic effect"]


@pytest.mark.parametrize("recover", [False, True])
async def test_actual_post_open_read_error_retries_only_the_model_handler(
    monkeypatch: pytest.MonkeyPatch,
    recover: bool,
) -> None:
    from langchain_core.exceptions import ModelConnectionError
    from openai import APIConnectionError

    seen = []
    markers: list[ModelAttempt] = []

    class CutStream(http.AsyncByteStream):
        def __init__(self, request: http.Request) -> None:
            self.request = request

        async def __aiter__(self):
            # Opening the HTTP stream succeeded and one actual SSE delta arrived.
            yield f"data: {json.dumps(_text('discarded post-open text'))}\n\n".encode()
            raise http.ReadError("synthetic post-open read failure", request=self.request)

    def respond(request: http.Request) -> http.Response:
        assert request.url.path == "/v1/responses"
        body = json.loads(request.content)
        seen.append(body)
        if len(seen) == 1:
            return http.Response(
                200, headers={"content-type": "text/event-stream"}, stream=CutStream(request)
            )
        events = [_text("complete after reconnect"), _terminal(body, len(seen))]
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
            }
        },
    )
    graph = build_langgraph_agent(
        model, [], "Complete the synthetic request.", recover_model_stream=recover
    )
    config = {"configurable": {"thread_id": "post-open-error"}}

    async def run() -> None:
        async for mode, chunk in graph.astream(
            {"messages": [HumanMessage(content="Synthetic request")]},
            config=config,
            stream_mode=["messages", "updates", "custom"],
            durability="sync",
        ):
            if mode == "custom" and isinstance(chunk, ModelAttempt):
                markers.append(chunk)

    if recover:
        await run()
    else:
        # Exact SDK wrapping may be direct ReadError or its actual typed
        # provider/LangChain connection wrapper; report the observed class.
        with pytest.raises((http.ReadError, APIConnectionError, ModelConnectionError)):
            await run()
    history = (await graph.aget_state(config)).values["messages"]
    assert sum(isinstance(m, HumanMessage) for m in history) == 1
    assert len(seen) == (2 if recover else 1)
    if recover:
        assert extract_text(history[-1].content) == "complete after reconnect"
        started = [m.key for m in markers if not m.reset]
        reset = [m.key for m in markers if m.reset]
        assert len(started) == 2 and reset == [started[0]]
        assert len([m for m in history if isinstance(m, AIMessage)]) == 1
    else:
        assert not [m for m in history if isinstance(m, AIMessage)]
        assert markers == []


@pytest.mark.parametrize("terminal", ["content_filter", "error", "refusal"])
async def test_explicit_terminal_outcomes_are_not_transport_retries(
    monkeypatch: pytest.MonkeyPatch,
    terminal: str,
) -> None:
    seen = []
    markers: list[ModelAttempt] = []

    def respond(request: http.Request) -> http.Response:
        assert request.url.path == "/v1/responses"
        body = json.loads(request.content)
        seen.append(body)
        if terminal == "content_filter":
            end = _terminal(body, 1, "incomplete")
            end["response"]["incomplete_details"] = {"reason": "content_filter"}
            frames = [_text("unfinished filtered reply"), end]
        elif terminal == "error":
            frames = [
                _text("unfinished explicitly failed reply"),
                {
                    "type": "error",
                    "code": "invalid_request_error",
                    "message": "synthetic explicit provider error",
                    "param": None,
                },
            ]
        else:
            refusal = "I cannot fulfill this synthetic request."
            end = _terminal(body, 1)
            end["response"]["output"] = [
                {
                    "id": "msg_refusal",
                    "type": "message",
                    "role": "assistant",
                    "status": "completed",
                    "content": [{"type": "refusal", "refusal": refusal}],
                }
            ]
            frames = [
                {
                    "type": "response.refusal.done",
                    "item_id": "msg_refusal",
                    "output_index": 0,
                    "content_index": 0,
                    "refusal": refusal,
                },
                end,
            ]
        return http.Response(
            200,
            headers={"content-type": "text/event-stream"},
            text="".join(f"data: {json.dumps(e)}\n\n" for e in frames),
        )

    _intercept(monkeypatch, respond)
    model = resolve_chat_model(
        "gateway:synthetic",
        {
            "gateway": {
                "base_url": "https://gateway.example.test/v1",
                "api_key": "fixture",
                "api_format": "responses",
            }
        },
    )
    graph = build_langgraph_agent(
        model, [], "Complete the synthetic request.", recover_model_stream=True
    )
    config = {"configurable": {"thread_id": "explicit-terminal"}}

    async def run() -> None:
        async for mode, chunk in graph.astream(
            {"messages": [HumanMessage(content="Synthetic request")]},
            config=config,
            stream_mode=["messages", "updates", "custom"],
            durability="sync",
        ):
            if mode == "custom" and isinstance(chunk, ModelAttempt):
                markers.append(chunk)

    if terminal == "content_filter":
        with pytest.raises(ModelReplyIncomplete) as failure:
            await run()
        assert failure.value.reply_failure == "content_filter"
    elif terminal == "error":
        with pytest.raises(ValueError, match="synthetic explicit provider error"):
            await run()
    else:
        await run()
    history = (await graph.aget_state(config)).values["messages"]
    assert sum(isinstance(m, HumanMessage) for m in history) == 1
    assert len(seen) == 1
    started = [m.key for m in markers if not m.reset]
    reset = [m.key for m in markers if m.reset]
    assert len(started) == 1
    if terminal == "refusal":
        # The completed refusal retains its provider status and isn't a network cut.
        assert isinstance(history[-1], AIMessage)
        assert history[-1].response_metadata.get("normalized_finish_reason") == "refusal"
        assert reset == []
    else:
        assert not any(isinstance(m, AIMessage) for m in history)
        assert reset == started

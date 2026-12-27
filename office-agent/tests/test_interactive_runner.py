"""Recorded passes at the interactive runner boundary, without a provider."""

from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from langchain_core.messages import AIMessage, AIMessageChunk, ToolMessage

from coscribe import runtime_lg


@pytest.mark.asyncio
async def test_interactive_pass_keeps_the_attempt_and_answers_each_pause(tmp_path: Path) -> None:
    chat = runtime_lg.chat_turn
    calls = [{"name": "Write", "id": key, "args": {"path": key}} for key in ("left", "right")]
    interrupts = [SimpleNamespace(id=c["id"], value={"action_requests": [c]}) for c in calls]
    first, second = uuid4(), uuid4()
    config = {"configurable": {"thread_id": "one"}}
    pauses = SimpleNamespace(next=("tools",), tasks=[SimpleNamespace(interrupts=interrupts)])
    answers = {c["id"]: {"decisions": [{"type": "approve"}]} for c in calls}

    class Model:
        started = False

        async def aget_state(self, config):
            return pauses if self.started else SimpleNamespace(values={})

        async def astream(self, data, *, config, stream_mode, durability):
            assert config["configurable"]["thread_id"] == "one"
            assert durability == "sync"
            if not self.started:
                self.started = True
                assert config["run_id"] == first
                message = data["messages"][0]
                assert message.content == "write both"
                assert message.response_metadata["coscribe_root"] == str(tmp_path.resolve())
                yield "updates", {"model": {"messages": [AIMessage(content="", tool_calls=calls)]}}
                return
            assert config["run_id"] == second
            assert data.resume == answers
            for c in reversed(calls):
                yield "messages", (ToolMessage("ok", tool_call_id=c["id"], name="Write"), {})
            yield (
                "messages",
                (
                    AIMessageChunk(
                        content="done",
                        usage_metadata={"input_tokens": 2, "output_tokens": 1, "total_tokens": 3},
                    ),
                    {},
                ),
            )

    model = Model()
    risks = {"Write": "WRITE_LOCAL"}
    run = chat.ChatPass(model, config, risks, chat.ChatInput("write both", False, tmp_path), first)
    (update,) = [event async for event in run.events(None)]
    assert [(c.call_id, c.risk) for c in update.calls] == [
        ("left", "WRITE_LOCAL"),
        ("right", "WRITE_LOCAL"),
    ]
    pending = await chat.chat_pauses(model, config)
    assert [(p.key, p.requests) for p in pending] == [(c["id"], [c]) for c in calls]
    resumed = chat.ChatPass(model, config, risks, chat.ChatAnswer(answers), second)
    right, left, reply = [event async for event in resumed.events(None)]
    assert [right.result.call_id, left.result.call_id] == ["right", "left"]
    assert reply.text == "done"
    assert resumed.finish_segment()[1]["total_tokens"] == 3
    assert "run_id" not in config


@pytest.mark.asyncio
async def test_side_calls_keep_roles_and_never_appear_as_the_turn_reply() -> None:
    from langgraph.constants import TAG_NOSTREAM

    from coscribe.conversation.side_chat import answer_side_question

    class Model:
        async def ainvoke(self, messages, *, config):
            assert config == {"tags": [TAG_NOSTREAM]}
            assert [m.type for m in messages] == ["system", "human", "ai", "human"]
            assert [m.content for m in messages[1:]] == ["first", "answer", "again"]
            return AIMessage(content=" recorded ")

    answer = await answer_side_question(
        Model(),
        "the conversation",
        [
            {"role": "user", "text": "first"},
            {"role": "assistant", "text": "answer"},
            {"role": "user", "text": "again"},
        ],
    )
    assert answer == "recorded"


@pytest.mark.asyncio
async def test_empty_rewind_is_not_clear_and_a_failed_clear_stays_failed() -> None:
    from unittest.mock import AsyncMock

    from langgraph.graph.message import REMOVE_ALL_MESSAGES

    agent = SimpleNamespace(aupdate_state=AsyncMock(side_effect=OSError("store unavailable")))
    chat = runtime_lg.chat_turn
    await chat.remove_history(agent, {}, [])
    agent.aupdate_state.assert_not_awaited()
    with pytest.raises(OSError, match="store unavailable"):
        await chat.remove_history(agent, {})
    assert agent.aupdate_state.await_args.args[1]["messages"][0].id == REMOVE_ALL_MESSAGES


@pytest.mark.asyncio
async def test_segment_keeps_split_arguments_and_usage_without_merging_reply_metadata(
    tmp_path: Path,
) -> None:
    chat = runtime_lg.chat_turn
    parts = [
        AIMessageChunk(
            "One moment.",
            id="resp_first",
            response_metadata={"created_at": 10.25},
            usage_metadata={"input_tokens": 5, "output_tokens": 2, "total_tokens": 7},
        ),
        AIMessageChunk(
            "",
            id="resp_next",
            tool_call_chunks=[{"name": "Read", "id": "call_a", "args": '{"path":', "index": 0}],
        ),
        AIMessageChunk(
            "",
            id="resp_next",
            response_metadata={"created_at": 11.75},
            tool_call_chunks=[{"name": None, "id": None, "args": '"a.txt"}', "index": 0}],
            usage_metadata={"input_tokens": 6, "output_tokens": 3, "total_tokens": 9},
        ),
    ]
    original = [part.model_dump() for part in parts]

    class Model:
        async def aget_state(self, config):
            return SimpleNamespace(values={})

        async def astream(self, data, **kwargs):
            for part in parts:
                yield "messages", (part, {})
            yield "updates", {"model": {}}

    run = chat.ChatPass(
        Model(), {}, {"Read": "READ"}, chat.ChatInput("read", False, tmp_path), uuid4()
    )
    first, start, end, update = [event async for event in run.events(None)]
    assert first.text == "One moment." and first.draft is None
    assert start.draft.tool_call_chunks[0]["args"] == '{"path":'
    assert end.draft.tool_call_chunks[0]["args"] == '{"path":"a.txt"}'
    assert update.draft == end.draft
    [call], usage = run.finish_segment()
    assert (call.call_id, call.tool, call.args) == ("call_a", "Read", {"path": "a.txt"})
    assert usage == {"input_tokens": 11, "output_tokens": 5, "total_tokens": 16}
    assert run.finish_segment() == ([], None)
    assert [part.model_dump() for part in parts] == original

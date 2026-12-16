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

        async def astream(self, data, *, config, stream_mode):
            assert config["configurable"]["thread_id"] == "one"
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

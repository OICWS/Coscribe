"""Replaying an interrupted outer node must not repeat its already-approved effect."""

from pathlib import Path
from typing import Any

from langchain_core.messages import HumanMessage, ToolMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from .test_workflow_agent_runner import Env, _calls, _says


async def test_resume_after_effect_before_next_approval(tmp_path: Path) -> None:
    from types import SimpleNamespace

    ran = []
    replies = []

    async def execute(state: dict[str, Any]) -> dict[str, Any]:
        # A replay reconstructs the child from the same intended call, before the next pause.
        env = Env(tmp_path, [_calls(("send_mail", {"to": "A"})), _says("done")])
        req = SimpleNamespace(instructions="Report", max_steps=4, max_tokens=None)
        agent = env.runner()._build(req, "fake:model", env.model)
        config = {"configurable": {"thread_id": "job/step"}}
        await agent.ainvoke({"messages": [HumanMessage(content="Report")]}, config)
        result = await agent.ainvoke(Command(resume={"decisions": [{"type": "approve"}]}), config)
        ran.extend(env.ran)
        replies.extend(m.content for m in result["messages"] if isinstance(m, ToolMessage))
        return {"approved": interrupt("Approve next step?")}

    graph = StateGraph(dict)
    graph.add_node("step", execute)
    graph.add_edge(START, "step")
    graph.add_edge("step", END)
    run = graph.compile(checkpointer=InMemorySaver())
    config = {"configurable": {"thread_id": "job"}}
    await run.ainvoke({}, config)
    assert ran == ["mail A"]
    await run.ainvoke(Command(resume=True), config)
    assert replies == ["sent", "sent"]
    assert ran == ["mail A"]


def _request() -> Any:
    from types import SimpleNamespace

    return SimpleNamespace(
        tool_call={"name": "send", "id": "c1", "args": {"to": "A", "body": "Hello"}},
        runtime=SimpleNamespace(config={"configurable": {"thread_id": "job"}}),
    )


def _gate(path: Path) -> Any:
    from coscribe.runtime import ToolMetadata
    from coscribe.runtime_lg.effects import RecordedEffects

    return RecordedEffects(path, {"send": ToolMetadata(risk_category="EXTERNAL")})


def test_crash_leaves_an_uncertain_intent_across_reopen(tmp_path: Path) -> None:
    import pytest

    def crash(request: Any) -> None:
        raise SystemExit

    with pytest.raises(SystemExit):
        _gate(tmp_path).invoke(_request(), crash)
    result = _gate(tmp_path).invoke(_request(), crash)
    assert result.status == "error" and "may already have happened" in result.content


async def test_duplicate_calls_claim_once_and_replay_the_result(tmp_path: Path) -> None:
    import asyncio

    ran = []
    release = asyncio.Event()
    entered = asyncio.Event()

    async def perform(request: Any) -> ToolMessage:
        ran.append(request.tool_call["id"])
        entered.set()
        await release.wait()
        return ToolMessage(content="sent", tool_call_id="c1")

    first = asyncio.create_task(_gate(tmp_path).ainvoke(_request(), perform))
    await entered.wait()
    other = _request()
    other.tool_call["args"] = {"body": "Hello", "to": "A"}
    try:
        pending = await asyncio.wait_for(_gate(tmp_path).ainvoke(other, perform), 5)
        assert "may already have happened" in pending.content
    finally:
        release.set()
    assert await first == await _gate(tmp_path).ainvoke(other, perform)
    assert ran == ["c1"]

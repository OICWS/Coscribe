"""Replaying an interrupted outer node must not repeat its already-approved effect."""

from pathlib import Path
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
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
        state={"messages": [AIMessage("", id="reply")]},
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


def test_delayed_child_and_fork_do_not_share_the_next_receipt(tmp_path: Path) -> None:
    from coscribe import file_history
    from coscribe.runtime_lg.subagents import _child_context

    executions = []

    def run(request: Any) -> ToolMessage:
        executions.append(file_history.current_request.get())
        return ToolMessage(content="saved", tool_call_id="c1")

    first = file_history.FileRequest(tmp_path, "chat", "first")
    with first.bind():
        child = _child_context("worker")
        saved = _gate(tmp_path).invoke(_request(), run)

    with file_history.FileRequest(tmp_path, "chat", "second").bind():
        assert child.run(file_history.current_request.get) == first
        assert child.run(_gate(tmp_path).invoke, _request(), None) == saved
        assert _gate(tmp_path).invoke(_request(), run) == saved
    with file_history.FileRequest(tmp_path, "fork", "first").bind():
        assert _gate(tmp_path).invoke(_request(), run) == saved
        assert _gate(tmp_path).invoke(_request(), run) == saved
    assert [(r.chat, r.key) for r in executions] == [
        ("chat", "first"),
        ("chat", "second"),
        ("fork", "first"),
    ]


async def test_request_channel_survives_removal_of_the_entire_visible_turn(
    tmp_path: Path, monkeypatch: Any
) -> None:
    from coscribe.runtime_lg import chat_turn

    from .test_prompt_cache import _RecordingModel, _session, _Socket

    model = _RecordingModel(responses=[_says("ok")])
    session = _session(tmp_path, monkeypatch, model, "chat", tmp_path / "folder")
    await session.handle_user_message("hello", _Socket())
    graph, config = session.lg_agent, session.config
    state = (await graph.aget_state(config)).values
    owner = state["request_id"]
    assert state["thread_id"] == "chat" and owner == state["messages"][0].id
    await chat_turn.compact_history(graph, config, state["messages"], "Summary")
    compact = (await graph.aget_state(config)).values
    assert len(compact["messages"]) == 1
    assert compact["messages"][0].id != owner
    assert compact["request_id"] == owner


def test_only_the_original_reply_replays_its_receipt(tmp_path: Path) -> None:
    from coscribe.file_history import FileRequest

    ran = []

    def perform(request: Any) -> ToolMessage:
        ran.append(request.state["messages"][-1].id)
        return ToolMessage(content=str(len(ran)), tool_call_id="c1")

    with FileRequest(tmp_path, "chat", "request").bind():
        first = _gate(tmp_path).invoke(_request(), perform)
    with FileRequest(tmp_path, "chat", "request").bind():
        other = _request()
        other.state["messages"] = [AIMessage("", id="later")]
        assert _gate(tmp_path).invoke(other, perform).content == "2"
        assert _gate(tmp_path).invoke(_request(), perform) == first
    assert ran == ["reply", "later"]

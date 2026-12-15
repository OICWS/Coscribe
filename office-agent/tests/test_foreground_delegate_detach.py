"""A pending approval keeps a real child alive until after the parent's next step."""

import asyncio
from pathlib import Path
from typing import Any

import pytest
from langchain_core.messages import AIMessage

from coscribe.tools import SubAgentTaskStore, running_subagent
from tests.test_code_agent import _Model, _replies, _run, _session, _Socket
from tests.test_code_agent import codex as codex


def _ordinary() -> list[AIMessage]:
    return [
        AIMessage(
            content="",
            tool_calls=[
                {
                    "name": "Agent",
                    "id": "delegate",
                    "args": {"description": "Make a file", "prompt": "Write notes.md"},
                }
            ],
        ),
        AIMessage(
            content="",
            tool_calls=[
                {
                    "name": "Write",
                    "id": "write",
                    "args": {"path": "notes.md", "content": "notes"},
                }
            ],
        ),
        AIMessage(content="answer to the follow-up"),
        AIMessage(content="child finished writing"),
    ]


async def _wait_for(socket: _Socket, kind: str) -> dict[str, Any]:
    async with asyncio.timeout(10):
        while not socket.of(kind):
            await asyncio.sleep(0.01)
    return socket.of(kind)[0]


@pytest.mark.parametrize("code", [False, True], ids=["agent", "code"])
async def test_steer_releases_parent_then_child_reports(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, codex: Any, code: bool
) -> None:
    replies = _replies("file") if code else _ordinary()
    model = _Model(responses=[*replies, AIMessage(content="report received")])
    session = _session(tmp_path, monkeypatch, codex, model)
    socket = _Socket()
    session.watch(socket)
    turn = asyncio.create_task(_run(session, socket))
    card = await _wait_for(socket, "approval_required")
    store = SubAgentTaskStore(tmp_path / "state")
    [child] = store.list_for_thread("t1")
    assert not child.background

    session.add_steer("s", "How is it going?", None)
    await asyncio.wait_for(asyncio.shield(turn), 1)
    assert socket.of("steers_delivered")
    [result] = socket.of("tool_result")
    assert child.task_id in str(result["result"])
    assert "moved to the background" in str(result["result"])
    assert store.load(child.task_id).background
    assert running_subagent(child.task_id) is not None

    session.resolve_approval(card["id"], True)
    notice = await _wait_for(socket, "turn_started")
    await asyncio.gather(*session._report_tasks)
    assert notice["text"].startswith("[Sub-agent finished]")
    assert child.task_id in notice["text"]
    assert ("patched" if code else "child finished writing") in notice["text"]
    assert store.load(child.task_id).reported


@pytest.mark.parametrize("steer_first", [False, True])
async def test_stop_cancels_foreground_child(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, codex: Any, steer_first: bool
) -> None:
    session = _session(tmp_path, monkeypatch, codex, _Model(responses=_ordinary()))
    socket = _Socket()
    turn = asyncio.create_task(_run(session, socket))
    await _wait_for(socket, "approval_required")
    if steer_first:
        session.add_steer("s", "How is it going?", None)
    session.request_stop()
    await asyncio.wait_for(turn, 5)
    [child] = SubAgentTaskStore(tmp_path / "state").list_for_thread("t1")
    assert child.status == "stopped"
    assert not child.background
    assert running_subagent(child.task_id) is None


@pytest.mark.parametrize("code", [False, True], ids=["agent", "code"])
async def test_follow_up_can_answer_but_cannot_race_a_delegate_write(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, codex: Any, code: bool
) -> None:
    replies = _replies("file") if code else _ordinary()
    competing = AIMessage(
        content="",
        tool_calls=[
            {
                "name": "Write",
                "id": "second",
                "args": {"path": "notes.md", "content": "parent copy"},
            }
        ],
    )
    replies.insert(1 if code else 2, competing)
    model = _Model(responses=[*replies, AIMessage(content="received")])
    session = _session(tmp_path, monkeypatch, codex, model)
    socket = _Socket()
    session.watch(socket)
    turn = asyncio.create_task(_run(session, socket))
    card = await _wait_for(socket, "approval_required")
    # Even a previously permitted parent write would race the child's pending change.
    session.preapproved_tools = frozenset({"Write"})
    session.add_steer("follow-up", "How is my document coming along?", None)
    try:
        await asyncio.wait_for(asyncio.shield(turn), 5)
        assert not (tmp_path / "workspace" / "notes.md").exists()
        assert len(socket.of("approval_required")) == 1
        assert "".join(event["text"] for event in socket.of("agent_delta")) == (
            "done" if code else "answer to the follow-up"
        )
        [child] = SubAgentTaskStore(tmp_path / "state").list_for_thread("t1")
        assert child.background and running_subagent(child.task_id) is not None
        assert any(
            child.task_id in str(e["result"])
            for e in socket.of("tool_result")
            if e["tool_name"] == "Write"
        )
    finally:
        session.resolve_approval(card["id"], True)
        await _wait_for(socket, "turn_started")
        await asyncio.gather(*session._report_tasks)


async def test_parent_answers_while_code_is_running_without_an_approval(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, codex: Any
) -> None:
    from coscribe.tools import stop_subagent_task

    reply = "The code task is still running."
    model = _Model(responses=[_replies("hang")[0], AIMessage(content=reply)])
    session = _session(tmp_path, monkeypatch, codex, model)
    socket = _Socket()
    session.watch(socket)
    turn = asyncio.create_task(_run(session, socket))
    started = await _wait_for(socket, "subagents_changed")
    task_id = started["task_id"]
    runner = running_subagent(task_id)
    assert runner is not None
    try:
        # The fake server waits for an interrupt, with no pending approval or timer.
        log = tmp_path / "requests.jsonl"
        async with asyncio.timeout(10):
            while not log.exists() or "turn/start" not in log.read_text(encoding="utf-8"):
                await asyncio.sleep(0.01)
        session.add_steer("s", "Is it still working?", None)
        await asyncio.wait_for(asyncio.shield(turn), 5)
        assert socket.of("steers_delivered") and not socket.of("approval_required")
        assert "".join(event["text"] for event in socket.of("agent_delta")) == reply
        [event] = socket.of("tool_result")
        assert task_id in str(event["result"])
        assert "moved to the background" in str(event["result"])
        [child] = SubAgentTaskStore(tmp_path / "state").list_for_thread("t1")
        assert child.background and child.status == "running" and not runner.done()
    finally:
        if not runner.done():
            stop_subagent_task(tmp_path / "state", task_id, by="assistant")
        await asyncio.wait_for(asyncio.gather(runner, turn, return_exceptions=True), 20)

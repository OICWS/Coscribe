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

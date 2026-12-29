# ruff: noqa: E402
"""Web tests: denying and stopping a turn, clearing, and healing orphaned tool calls."""

import asyncio
import contextlib
import threading
from pathlib import Path

import pytest

pytest.importorskip("langgraph", reason="needs the langgraph_spike extra installed")

from langchain_core.messages import (
    AIMessage,
    HumanMessage,
    ToolMessage,
)

from coscribe.runtime_lg.audit import AuditLog

from .helpers import (
    FakeToolCallingChatModel,
    HangingChatModel,
    _client_lg,
    _receive_until,
    _tool_call,
)


def test_write_file_denied_is_not_executed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    call = _tool_call("call_1", "Write", {"path": "note.txt", "content": "hi"})
    fake_model = FakeToolCallingChatModel(
        responses=[
            AIMessage(content="", tool_calls=[call]),
            AIMessage(content="ok, cancelled"),
        ]
    )
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        with client.websocket_connect("/ws/t3") as ws:
            ws.receive_json()  # state
            ws.receive_json()  # history
            ws.send_json({"type": "user_message", "text": "write hi to note.txt"})

            approval = ws.receive_json()
            ws.send_json({"type": "approval_response", "id": approval["id"], "approved": False})
            messages = _receive_until(ws, "tasks_changed")

    agent_message = next(m for m in messages if m["type"] == "agent_message")
    assert agent_message["text"] == "ok, cancelled"
    assert not (tmp_path / "workspace" / "note.txt").exists()

    entries = AuditLog(tmp_path / "state").read_all()
    assert len(entries) == 1
    assert entries[0].decision == "reject"
    assert entries[0].reason == "human"


def test_clear_queues_behind_a_pending_turn_instead_of_racing_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Regression coverage for _turn_lock (see its docstring in __init__):
    a message sent while a turn is still pending on approval must *queue*
    behind it, not run concurrently -- so /clear here can't even reach its
    own "is anything pending?" check until the first turn's approval is
    answered and that turn fully finishes. Before _turn_lock existed, this
    exact scenario used to run /clear concurrently and see the pending
    approval immediately (asserted as an error); now it can't be observed
    at all through this path, since the lock always resolves the earlier
    turn first -- see _handle_clear's docstring for the one narrow window
    where that guard is still reachable."""
    call = _tool_call("call_1", "Write", {"path": "note.txt", "content": "hi"})
    fake_model = FakeToolCallingChatModel(
        responses=[AIMessage(content="", tool_calls=[call]), AIMessage(content="done")]
    )
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        with client.websocket_connect("/ws/t_clear2") as ws:
            ws.receive_json()  # state
            ws.receive_json()  # history
            ws.send_json({"type": "user_message", "text": "write hi to note.txt"})
            approval = ws.receive_json()
            assert approval["type"] == "approval_required"

            # Queues behind _turn_lock -- nothing happens with this until
            # the pending approval below is answered.
            ws.send_json({"type": "user_message", "text": "/clear"})

            ws.send_json({"type": "approval_response", "id": approval["id"], "approved": True})
            first_turn_messages = _receive_until(ws, "tasks_changed")
            cleared = ws.receive_json()

    assert cleared == {"type": "cleared"}
    agent_message = next(m for m in first_turn_messages if m["type"] == "agent_message")
    assert agent_message["text"] == "done"


def test_stop_denies_pending_approval_and_marks_reply_stopped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    call = _tool_call("call_1", "Write", {"path": "note.txt", "content": "hi"})
    fake_model = FakeToolCallingChatModel(
        responses=[AIMessage(content="", tool_calls=[call]), AIMessage(content="done")]
    )
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        with client.websocket_connect("/ws/t_stop") as ws:
            ws.receive_json()  # state
            ws.receive_json()  # history
            ws.send_json({"type": "user_message", "text": "write hi to note.txt"})
            approval = ws.receive_json()
            assert approval["type"] == "approval_required"

            ws.send_json({"type": "stop"})
            messages = _receive_until(ws, "tasks_changed")

    agent_message = next(m for m in messages if m["type"] == "agent_message")
    assert "[stopped]" in agent_message["text"]
    assert not (tmp_path / "workspace" / "note.txt").exists()


def test_stop_hard_cancels_a_turn_stuck_inside_the_model_call(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Real, user-reported bug: a provider SDK stuck in its own internal
    retry/backoff loop (e.g. langchain_google_genai on a Gemini quota
    error) never yields a chunk for the cooperative _stop_requested check
    to run against, so Stop did nothing for however long that loop ran
    (up to ~60-90s). request_stop() now hard-cancels the turn's own task
    whenever there's nothing pending to resolve instead (see its
    docstring) -- this proves the cancellation actually reaches a call
    genuinely stuck mid-stream, not just one paused between chunks."""
    started = threading.Event()
    fake_model = HangingChatModel(started=started)
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        with client.websocket_connect("/ws/t_hard_stop") as ws:
            ws.receive_json()  # state
            ws.receive_json()  # history
            ws.send_json({"type": "user_message", "text": "hello"})

            # Wait until the turn has genuinely entered the hanging model
            # call (and _current_turn_task is therefore assigned) before
            # sending stop -- otherwise this races request_stop() against
            # handle_user_message's own task assignment.
            assert started.wait(timeout=5), "model call never started"

            ws.send_json({"type": "stop"})
            # HangingChatModel's _astream awaits asyncio.sleep(999) -- if
            # cancellation isn't actually reaching it, this receive blocks
            # for the test's own default timeout and fails loudly rather
            # than hanging for 999s.
            agent_message = ws.receive_json()
            # The task panel refreshes on this after any turn, a stopped one too.
            refresh = ws.receive_json()

    assert agent_message["type"] == "agent_message"
    assert agent_message["text"] == "[stopped]"
    assert refresh["type"] == "tasks_changed"


def test_close_orphaned_tool_calls_commits_a_finished_parallel_calls_uncommitted_result() -> None:
    """Parallel tool calls, cancelled while one is still running: the one
    that finished only has an uncommitted pending write, which aget_state
    shows but a fresh input would drop. Its real result must survive, and
    only the unfinished call gets the placeholder."""
    from langchain.agents import create_agent
    from langchain_core.messages import ToolCall
    from langgraph.checkpoint.memory import InMemorySaver

    from coscribe.conversation.history import (
        close_orphaned_tool_calls as _close_orphaned_tool_calls,
    )
    from coscribe.runtime_lg.tool_calls import ORPHANED_TOOL_CALL_NOTE

    started = threading.Event()
    release = threading.Event()

    def fast(q: str) -> str:
        """Fast lookup."""
        return "fast result"

    def slow(q: str) -> str:
        """Slow lookup."""
        started.set()
        release.wait(timeout=10)
        return "slow result"

    model = FakeToolCallingChatModel(
        responses=[
            AIMessage(
                content="",
                tool_calls=[
                    ToolCall(name="fast", args={"q": "a"}, id="fast_call"),
                    ToolCall(name="slow", args={"q": "b"}, id="slow_call"),
                ],
            ),
            AIMessage(content="hi"),
        ]
    )
    agent = create_agent(model, [fast, slow], checkpointer=InMemorySaver())
    config = {"configurable": {"thread_id": "t"}}

    async def scenario() -> None:
        turn = asyncio.create_task(
            agent.ainvoke({"messages": [HumanMessage(content="go")]}, config)
        )
        await asyncio.to_thread(started.wait, 5)
        await asyncio.sleep(0.2)
        turn.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await turn
        release.set()
        assert await _close_orphaned_tool_calls(agent, config) is True
        await agent.ainvoke({"messages": [HumanMessage(content="say hi")]}, config)

    try:
        asyncio.run(scenario())
    finally:
        release.set()

    history = model.received[-1]
    tool_messages = {m.tool_call_id: m.content for m in history if isinstance(m, ToolMessage)}
    assert tool_messages == {"fast_call": "fast result", "slow_call": ORPHANED_TOOL_CALL_NOTE}
    assert isinstance(history[-1], HumanMessage)


def test_close_orphaned_tool_calls_commits_a_finished_tools_uncommitted_write() -> None:
    """Every tool call finished, but the superstep never committed: the
    ToolMessage exists only as a pending write, visible through aget_state
    yet dropped by a fresh input -- the exact state a live DeepSeek thread
    was found in. Nothing needs a placeholder; the write must still be
    committed or the model sees the orphan anyway."""
    from langchain.agents import create_agent
    from langchain_core.messages import ToolCall
    from langgraph.checkpoint.memory import InMemorySaver

    from coscribe.conversation.history import (
        close_orphaned_tool_calls as _close_orphaned_tool_calls,
    )

    def lookup(q: str) -> str:
        """Look something up."""
        return "unused"

    checkpointer = InMemorySaver()
    model = FakeToolCallingChatModel(responses=[AIMessage(content="hi")])
    agent = create_agent(model, [lookup], checkpointer=checkpointer)
    config = {"configurable": {"thread_id": "t"}}
    call = ToolCall(name="lookup", args={"q": "a"}, id="call_1")

    async def scenario() -> None:
        await agent.aupdate_state(
            config,
            {"messages": [HumanMessage(content="go"), AIMessage(content="", tool_calls=[call])]},
            as_node="model",
        )
        state = await agent.aget_state(config)
        await checkpointer.aput_writes(
            state.config,
            [("messages", [ToolMessage(content="real result", tool_call_id="call_1")])],
            state.tasks[0].id,
        )
        assert await _close_orphaned_tool_calls(agent, config) is True
        await agent.ainvoke({"messages": [HumanMessage(content="say hi")]}, config)

    asyncio.run(scenario())

    history = model.received[-1]
    assert [type(m).__name__ for m in history] == [
        "HumanMessage",
        "AIMessage",
        "ToolMessage",
        "HumanMessage",
    ]
    assert history[2].content == "real result"


def test_detach_command_reaches_the_command_waiting_on_that_script(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coscribe.tools.exec import running

    heard: list[asyncio.AbstractEventLoop | None] = []

    class _Waiting:
        def detach(self, loop: asyncio.AbstractEventLoop | None, why: str = "user") -> None:
            heard.append(loop)

    monkeypatch.setitem(running._RUNNING, ("t_detach", "print(1)"), _Waiting())  # type: ignore[arg-type]
    fake_model = FakeToolCallingChatModel(responses=[AIMessage(content="ok")])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        with client.websocket_connect("/ws/t_detach") as ws:
            ws.receive_json()  # state
            ws.receive_json()  # history
            ws.send_json({"type": "detach_command", "script": "print(1)"})
            ws.send_json({"type": "detach_command", "script": "print(2)"})
            # A later message answered proves the two above were taken off the socket.
            ws.send_json({"type": "user_message", "text": "hi"})
            _receive_until(ws, "tasks_changed")
    assert len(heard) == 1 and heard[0] is not None


def test_a_stop_with_no_turn_running_tells_the_page_none_runs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A page that thinks a reply is running waits for its end after Stop, and "Send now" holds
    the person's notes until then; with no turn on the server nothing else would end the wait."""
    fake_model = FakeToolCallingChatModel(responses=[AIMessage(content="hi")])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        with client.websocket_connect("/ws/t_stop_idle") as ws:
            ws.receive_json()  # state
            ws.receive_json()  # history
            ws.send_json({"type": "user_message", "text": "hello"})
            _receive_until(ws, "tasks_changed")  # the turn ended; the page missed it
            ws.send_json({"type": "stop"})
            state = ws.receive_json()

    assert state["type"] == "state"
    assert state["turn_in_flight"] is False


def test_a_turn_does_not_start_on_a_nearly_full_disk(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coscribe.runtime_lg import checkpoint_store

    fake_model = FakeToolCallingChatModel(
        responses=[AIMessage(content="first"), AIMessage(content="never")]
    )
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        with client.websocket_connect("/ws/t_full_disk?identity=1") as ws:
            ws.receive_json()  # state
            ws.receive_json()  # history
            ws.send_json({"type": "user_message", "text": "hello", "request_id": "select"})
            [saved] = [
                e for e in _receive_until(ws, "tasks_changed") if e["type"] == "message_saved"
            ]
            target = {"view_id": saved["view_id"], "message_id": saved["message_id"]}
            monkeypatch.setattr(checkpoint_store, "free_space", lambda path: 300 * 1024 * 1024)
            ws.send_json({"type": "user_message", "text": "again"})
            error = ws.receive_json()
            # Editing an earlier message starts a turn too.
            ws.send_json(
                {"type": "edit_message", **target, "request_id": "edit", "text": "hello, edited"}
            )
            # The page already shows the edit, so the stored history comes back first.
            restored = ws.receive_json()
            edit_error = ws.receive_json()
        with client.websocket_connect("/ws/t_full_disk") as ws:
            ws.receive_json()  # state
            history = ws.receive_json()

    assert error["type"] == "error"
    assert error["message"].startswith("Only 300 MB is free")
    assert "Free up at least 1 GB" in error["message"]
    assert edit_error == error
    assert restored["type"] == "history"
    assert [e["text"] for e in restored["entries"]] == ["hello", "first"]
    assert [e["text"] for e in history["entries"]] == ["hello", "first"]


def test_a_running_turn_stops_before_the_disk_fills(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coscribe.runtime_lg import checkpoint_store

    # Enough room to start; the turn's own checkpoint writes then find the disk nearly full.
    answers = iter([2048 * 1024 * 1024])
    fake_model = FakeToolCallingChatModel(responses=[AIMessage(content="all done")])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        monkeypatch.setattr(
            checkpoint_store, "free_space", lambda path: next(answers, 200 * 1024 * 1024)
        )
        with client.websocket_connect("/ws/t_filling") as ws:
            ws.receive_json()  # state
            ws.receive_json()  # history
            ws.send_json({"type": "user_message", "text": "hello"})
            seen = _receive_until(ws, "tasks_changed")
            if not any(m["type"] == "error" for m in seen):
                seen.append(ws.receive_json())

    reply = next(m for m in seen if m["type"] == "agent_message")
    error = next(m for m in seen if m["type"] == "error")
    assert reply["text"] == "[stopped]"
    assert error["message"].startswith("Only 200 MB is free")
    assert "stopped before the disk filled up" in error["message"]


@pytest.mark.parametrize("outcome", ["stopped", "provider_error", "before_save"])
def test_only_committed_inputs_get_a_receipt_when_the_reply_is_interrupted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, outcome: str
) -> None:
    from coscribe.conversation.session import ChatSessionLG

    class FailedModel(FakeToolCallingChatModel):
        def _stream(self, *args, **kwargs):
            raise ValueError("Synthetic provider error")

    async def before_save(self, turn_input, websocket):
        # A generated ID without a committed checkpoint cannot identify a saved row.
        turn_input.message.id = "not-committed"
        raise ValueError("Synthetic failure before saving")

    if outcome == "before_save":
        monkeypatch.setattr(ChatSessionLG, "_stream_turn", before_save)
    started = threading.Event()
    model = HangingChatModel(started=started) if outcome == "stopped" else FailedModel(responses=[])
    path = "/ws/interrupted?identity=1"
    with _client_lg(tmp_path, monkeypatch, model) as client:
        with client.websocket_connect(path) as ws:
            view = _receive_until(ws, "history")[-1]["view_id"]
            ws.send_json({"type": "user_message", "text": "hello", "request_id": "first"})
            if outcome == "stopped":
                assert started.wait(timeout=5)
                ws.send_json({"type": "stop"})
                events = _receive_until(ws, "tasks_changed")
                assert [e["text"] for e in events if e["type"] == "agent_message"] == ["[stopped]"]
            else:
                events = _receive_until(ws, "error")
            receipts = [e for e in events if e["type"] == "message_saved"]
        with client.websocket_connect(path) as ws:
            history = _receive_until(ws, "history")[-1]
            users = [e for e in history["entries"] if e["kind"] == "user"]
            if outcome == "before_save":
                assert not users and not receipts
            else:
                [user] = users
                assert user["text"] == "hello" and user["message_id"]
                assert receipts == [
                    {
                        "type": "message_saved",
                        "request_id": "first",
                        "message_id": user["message_id"],
                        "view_id": view,
                    }
                ]


def test_deliberate_stop_before_save_identifies_only_its_request(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from coscribe.conversation.session import ChatSessionLG

    entered = threading.Event()
    blocked = asyncio.Event()
    hook = ChatSessionLG._run_observational_hooks

    async def hold(self, event, payload):
        if event == "UserPromptSubmit":
            entered.set()
            await asyncio.wait_for(blocked.wait(), 20)
        await hook(self, event, payload)

    monkeypatch.setattr(ChatSessionLG, "_run_observational_hooks", hold)
    model = FakeToolCallingChatModel(responses=[AIMessage("unexpected")])
    path = "/ws/stop-before-save?identity=1"
    with _client_lg(tmp_path, monkeypatch, model) as client:
        with client.websocket_connect(path) as ws:
            _receive_until(ws, "history")
            ws.send_json({"type": "user_message", "text": "draft", "request_id": "stopped"})
            assert entered.wait(10)
            ws.send_json({"type": "stop"})
            events = _receive_until(ws, "tasks_changed")
            assert [e["text"] for e in events if e["type"] == "agent_message"] == ["[stopped]"]
            assert not any(e["type"] == "message_saved" for e in events)
            assert events[-1]["stopped_request_id"] == "stopped"
        with client.websocket_connect(path) as ws:
            history = _receive_until(ws, "history")[-1]
            assert not history["entries"]
            assert not history.get("interrupted_reply")
            assert len(model.received) == 0

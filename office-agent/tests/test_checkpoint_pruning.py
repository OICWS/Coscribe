"""Bug 51: a conversation's checkpoints must not grow with the square of its length."""

from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("langgraph", reason="needs the langgraph_spike extra installed")

from langchain_core.messages import AIMessage, HumanMessage, RemoveMessage, ToolMessage
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.graph.message import REMOVE_ALL_MESSAGES
from langgraph.types import Command, interrupt

from coscribe.runtime_lg import CheckpointConversations

PAYLOAD = "x" * 8192


def _agent(checkpointer: Any, *, ask: bool = False) -> Any:
    """Three checkpointed steps per turn, like a model call, a tool and the reply."""

    def call(state: MessagesState) -> dict[str, Any]:
        n = len(state["messages"])
        return {
            "messages": [
                AIMessage(content="", tool_calls=[{"name": "Read", "args": {}, "id": f"c{n}"}])
            ]
        }

    def tool(state: MessagesState) -> dict[str, Any]:
        if ask:
            interrupt({"approve": "Write"})
        call_id = state["messages"][-1].tool_calls[0]["id"]
        return {"messages": [ToolMessage(content=PAYLOAD, tool_call_id=call_id)]}

    def reply(state: MessagesState) -> dict[str, Any]:
        return {"messages": [AIMessage(content="done")]}

    graph = StateGraph(MessagesState)
    graph.add_node("call", call)
    graph.add_node("tool", tool)
    graph.add_node("reply", reply)
    graph.add_edge(START, "call")
    graph.add_edge("call", "tool")
    graph.add_edge("tool", "reply")
    graph.add_edge("reply", END)
    return graph.compile(checkpointer=checkpointer)


async def _turns(agent: Any, thread: str, count: int, prune: bool) -> None:
    config = {"configurable": {"thread_id": thread}}
    for i in range(count):
        await agent.ainvoke({"messages": [HumanMessage(content=f"turn {i}")]}, config)
        if prune:
            await CheckpointConversations.prune(agent.checkpointer, thread)


async def _stored_bytes(saver: AsyncSqliteSaver, thread: str) -> int:
    cursor = await saver.conn.execute(
        "SELECT COALESCE(SUM(LENGTH(checkpoint)), 0) FROM checkpoints WHERE thread_id = ?",
        (thread,),
    )
    row = await cursor.fetchone()
    return int(row[0])


async def _texts(agent: Any, thread: str) -> list[Any]:
    state = await agent.aget_state({"configurable": {"thread_id": thread}})
    return [(m.id, m.content) for m in state.values["messages"]]


async def test_storage_stays_within_a_fixed_multiple_of_the_latest_checkpoint(
    tmp_path: Path,
) -> None:
    async with CheckpointConversations.open(tmp_path / "cp.db") as saver:
        agent = _agent(saver)
        await _turns(agent, "kept", 16, prune=False)
        await _turns(agent, "pruned", 16, prune=True)
        unpruned = await _stored_bytes(saver, "kept")
        pruned = await _stored_bytes(saver, "pruned")
        kept_texts = [c for _, c in await _texts(agent, "kept")]
        pruned_texts = [c for _, c in await _texts(agent, "pruned")]
        latest = (await saver.aget_tuple({"configurable": {"thread_id": "pruned"}})).checkpoint
        latest_bytes = len(saver.serde.dumps_typed(latest)[1])

    # Even with every step retained, each 8 KiB result lives in its chat file once.
    logs = list((tmp_path / "chats").glob("*.jsonl"))
    assert len(logs) == 2
    assert all(path.read_bytes().count(PAYLOAD.encode()) == 16 for path in logs)
    assert pruned < unpruned < latest_bytes
    assert pruned < 3 * latest_bytes
    assert pruned_texts == kept_texts


async def test_paging_back_still_finds_each_compacted_epoch(tmp_path: Path) -> None:
    async with CheckpointConversations.open(tmp_path / "cp.db") as saver:
        agent = _agent(saver)
        config = {"configurable": {"thread_id": "t"}}
        await _turns(agent, "t", 3, prune=True)
        first_epoch = await _texts(agent, "t")
        summary = HumanMessage(content="Context compacted", id="summary-1")
        await agent.aupdate_state(
            config, {"messages": [RemoveMessage(id=REMOVE_ALL_MESSAGES), summary]}
        )
        await _turns(agent, "t", 3, prune=True)
        current = await _texts(agent, "t")
        # A clear (or rewind) is a removal too; what it removed stays reachable.
        await agent.aupdate_state(config, {"messages": [RemoveMessage(id=REMOVE_ALL_MESSAGES)]})
        await _turns(agent, "t", 1, prune=True)

        history = [
            [(m.id, m.content) for m in s.values.get("messages", [])]
            async for s in agent.aget_state_history(config)
        ]

    assert first_epoch in history
    assert current in history
    assert current[0][0] == "summary-1"
    assert len(history) <= 5


async def test_an_open_approval_resumes_after_a_restart(tmp_path: Path) -> None:
    path = tmp_path / "cp.db"
    config = {"configurable": {"thread_id": "t"}}
    async with CheckpointConversations.open(path) as saver:
        await _turns(_agent(saver), "t", 2, prune=True)
        asking = _agent(saver, ask=True)
        await asking.ainvoke({"messages": [HumanMessage(content="write it")]}, config)
        await CheckpointConversations.prune(saver, "t")
        assert (await asking.aget_state(config)).next == ("tool",)

    async with CheckpointConversations.open(path) as reopened:
        resumed = _agent(reopened, ask=True)
        state = await resumed.aget_state(config)
        assert state.tasks[0].interrupts[0].value == {"approve": "Write"}
        await resumed.ainvoke(Command(resume=True), config)
        texts = [c for _, c in await _texts(resumed, "t")]

    assert texts[-4:] == ["write it", "", PAYLOAD, "done"]
    assert texts.count("done") == 3


async def test_other_threads_and_namespaces_are_untouched(tmp_path: Path) -> None:
    async with CheckpointConversations.open(tmp_path / "cp.db") as saver:
        agent = _agent(saver)
        await _turns(agent, "mine", 3, prune=False)
        await _turns(agent, "other", 3, prune=False)
        cursor = await saver.conn.execute(
            "SELECT checkpoint_id, checkpoint FROM checkpoints WHERE thread_id = 'other'"
        )
        before = await cursor.fetchall()
        removed = await CheckpointConversations.prune(saver, "mine")
        cursor = await saver.conn.execute(
            "SELECT checkpoint_id, checkpoint FROM checkpoints WHERE thread_id = 'other'"
        )
        after = await cursor.fetchall()

    assert removed > 0
    assert after == before


async def test_a_saver_without_sqlite_is_left_alone() -> None:
    from langgraph.checkpoint.memory import InMemorySaver

    assert await CheckpointConversations.prune(InMemorySaver(), "t") == 0


def _long_turn(checkpointer: Any, steps: int) -> Any:
    """One turn of many tool calls, like a long task that never hands back."""

    def call(state: MessagesState) -> dict[str, Any]:
        n = len(state["messages"])
        return {
            "messages": [
                AIMessage(content="", tool_calls=[{"name": "Read", "args": {}, "id": f"c{n}"}])
            ]
        }

    def tool(state: MessagesState) -> dict[str, Any]:
        call_id = state["messages"][-1].tool_calls[0]["id"]
        return {"messages": [ToolMessage(content=PAYLOAD, tool_call_id=call_id)]}

    def more(state: MessagesState) -> str:
        return "call" if len(state["messages"]) < 2 * steps else END

    graph = StateGraph(MessagesState)
    graph.add_node("call", call)
    graph.add_node("tool", tool)
    graph.add_edge(START, "call")
    graph.add_edge("call", "tool")
    graph.add_conditional_edges("tool", more)
    return graph.compile(checkpointer=checkpointer)


async def _rows(saver: Any, thread: str) -> int:
    cursor = await saver.conn.execute(
        "SELECT COUNT(*) FROM checkpoints WHERE thread_id = ?", (thread,)
    )
    return int((await cursor.fetchone())[0])


async def test_a_single_long_turn_stays_bounded_while_it_runs(tmp_path: Path) -> None:
    from coscribe.runtime_lg.checkpoint_store import BoundedSqliteSaver

    peak = {"rows": 0}
    async with CheckpointConversations.open(tmp_path / "cp.db") as saver:
        original = BoundedSqliteSaver.aput

        async def counting(self: Any, *args: Any) -> Any:
            saved = await original(self, *args)
            peak["rows"] = max(peak["rows"], await _rows(self, "long"))
            return saved

        CheckpointConversations.bound(saver, "long", lambda free: None)
        agent = _long_turn(saver, 60)
        saver.aput = counting.__get__(saver)  # type: ignore[method-assign]
        config = {"configurable": {"thread_id": "long", "recursion_limit": 1000}}
        await agent.ainvoke({"messages": [HumanMessage(content="read them all")]}, config)
        stored = await _stored_bytes(saver, "long")
        latest = (await saver.aget_tuple(config)).checkpoint
        texts = [c for _, c in await _texts(agent, "long")]

    # 120 steps would keep about 120 copies of a growing history; four is the bound.
    assert peak["rows"] <= 4
    assert stored < 3 * len(saver.serde.dumps_typed(latest)[1])
    assert texts.count(PAYLOAD) == 60


async def test_a_released_or_deleted_chat_is_not_kept_by_the_saver(tmp_path: Path) -> None:
    import gc
    import weakref

    class Session:
        def stop(self, free: int) -> None:
            pass

    async with CheckpointConversations.open(tmp_path / "cp.db") as saver:
        session = Session()
        alive = weakref.ref(session)
        CheckpointConversations.bound(saver, "kept", session.stop)
        del session
        gc.collect()
        assert alive() is None
        CheckpointConversations.bound(saver, "gone", lambda free: None)
        await saver.adelete_thread("gone")
        assert "gone" not in saver._bounded


async def test_the_latest_checkpoint_and_its_parent_survive_a_prune(tmp_path: Path) -> None:
    async with CheckpointConversations.open(tmp_path / "cp.db") as saver:
        agent = _agent(saver)
        await _turns(agent, "t", 3, prune=True)
        latest = await saver.aget_tuple({"configurable": {"thread_id": "t"}})
        parent = latest.parent_config
        assert parent is not None
        assert await saver.aget_tuple(parent) is not None


async def test_low_space_stops_a_chat_and_fails_other_runs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coscribe.runtime_lg import checkpoint_store
    from coscribe.runtime_lg.checkpoint_store import STOP_RESERVE, LowDiskSpace

    stops: list[int] = []
    async with CheckpointConversations.open(tmp_path / "cp.db") as saver:
        assert CheckpointConversations.short_of_start(saver) is None
        CheckpointConversations.bound(saver, "chat", stops.append)
        monkeypatch.setattr(checkpoint_store, "free_space", lambda path: STOP_RESERVE - 1)
        assert CheckpointConversations.short_of_start(saver) == STOP_RESERVE - 1
        agent = _agent(saver)
        await agent.ainvoke(
            {"messages": [HumanMessage(content="go")]}, {"configurable": {"thread_id": "chat"}}
        )
        with pytest.raises(LowDiskSpace):
            await agent.ainvoke(
                {"messages": [HumanMessage(content="go")]},
                {"configurable": {"thread_id": "scheduled-x-1"}},
            )
        # A finished task's result is still recorded; only the next checkpoint is refused.
        written = {
            "configurable": {
                "thread_id": "scheduled-x-1",
                "checkpoint_ns": "",
                "checkpoint_id": "1",
            }
        }
        await saver.aput_writes(written, [("messages", "done")], "task-1")
        cursor = await saver.conn.execute(
            "SELECT COUNT(*) FROM writes WHERE thread_id = 'scheduled-x-1' AND task_id = 'task-1'"
        )
        assert (await cursor.fetchone())[0] == 1
        monkeypatch.setattr(checkpoint_store, "free_space", lambda path: 1)
        with pytest.raises(LowDiskSpace):
            await saver.aput_writes(written, [("messages", "late")], "task-2")
        with pytest.raises(LowDiskSpace):
            await agent.ainvoke(
                {"messages": [HumanMessage(content="again")]},
                {"configurable": {"thread_id": "chat"}},
            )

    assert stops and stops[0] == STOP_RESERVE - 1


async def test_a_run_refused_on_low_space_keeps_its_finished_results(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Chat turns write checkpoints synchronously, so a refused checkpoint stops the run
    before another tool acts, and the results already finished stay in its state."""
    from coscribe.runtime_lg import checkpoint_store
    from coscribe.runtime_lg.checkpoint_store import STOP_RESERVE, LowDiskSpace

    low = [False]
    ran: list[str] = []
    monkeypatch.setattr(
        checkpoint_store, "free_space", lambda path: STOP_RESERVE - 1 if low[0] else 10**12
    )

    def call(state: MessagesState) -> dict[str, Any]:
        n = len(state["messages"])
        if n >= 6:
            return {"messages": [AIMessage(content="done")]}
        return {
            "messages": [
                AIMessage(content="", tool_calls=[{"name": "Read", "args": {}, "id": f"c{n}"}])
            ]
        }

    def tool(state: MessagesState) -> dict[str, Any]:
        call_id = state["messages"][-1].tool_calls[0]["id"]
        ran.append(call_id)
        low[0] = len(ran) == 2
        return {"messages": [ToolMessage(content="read", tool_call_id=call_id)]}

    graph = StateGraph(MessagesState)
    graph.add_node("call", call)
    graph.add_node("tool", tool)
    graph.add_edge(START, "call")
    graph.add_conditional_edges(
        "call", lambda state: "tool" if state["messages"][-1].tool_calls else END
    )
    graph.add_edge("tool", "call")
    config = {"configurable": {"thread_id": "scheduled-x-1"}}
    async with CheckpointConversations.open(tmp_path / "cp.db") as saver:
        agent = graph.compile(checkpointer=saver)
        with pytest.raises(LowDiskSpace):
            await agent.ainvoke({"messages": [HumanMessage("go")]}, config, durability="sync")
        low[0] = False
        state = await agent.aget_state(config)
        cursor = await saver.conn.execute(
            "SELECT COUNT(*) FROM writes AS w WHERE NOT EXISTS (SELECT 1 FROM checkpoints AS c"
            " WHERE c.thread_id = w.thread_id AND c.checkpoint_id = w.checkpoint_id)"
        )
        orphaned = (await cursor.fetchone())[0]

    kept = [m.tool_call_id for m in state.values["messages"] if isinstance(m, ToolMessage)]
    assert ran == ["c1", "c3"]
    assert kept == ran
    assert orphaned == 0


async def test_stored_chats_are_trimmed_but_runs_are_not(tmp_path: Path) -> None:
    async with CheckpointConversations.open(tmp_path / "cp.db") as saver:
        agent = _agent(saver)
        for thread in ("chat", "scheduled-t-1", "run~step~1"):
            if thread != "chat":
                CheckpointConversations.bound(saver, thread, lambda free: None)
            await _turns(agent, thread, 3, prune=False)
        before = {t: await _rows(saver, t) for t in ("chat", "scheduled-t-1", "run~step~1")}
        assert len(set(before.values())) == 1
        assert await CheckpointConversations.prune(saver, "run~step~1") == 0
        assert await CheckpointConversations.prune(saver, "scheduled-t-1") == 0
        removed = await CheckpointConversations(saver).prune_stored()
        after = {t: await _rows(saver, t) for t in before}

    assert removed > 0
    assert after["chat"] < before["chat"]
    assert after["scheduled-t-1"] == before["scheduled-t-1"]
    assert after["run~step~1"] == before["run~step~1"]


async def test_a_failed_append_keeps_the_previous_recovery_points(tmp_path, monkeypatch):
    import os
    import sqlite3

    from langgraph.checkpoint.base import empty_checkpoint

    async with CheckpointConversations.open(tmp_path / "cp.db") as saver:
        root = {"configurable": {"thread_id": "chat", "checkpoint_ns": ""}}
        cfg = root
        CheckpointConversations.bound(saver, "chat", lambda free: None)

        def full(_fd):
            raise OSError("full")

        saved = []
        chat = []
        for i in range(3):
            chat.append(HumanMessage(str(i), id=str(i)))
            cp = empty_checkpoint()
            cp["channel_values"]["messages"] = chat[:]
            if i == 2:
                with monkeypatch.context() as fault:
                    fault.setattr(os, "fsync", full)
                    with pytest.raises(OSError, match="full"):
                        await saver.aput(cfg, cp, {}, {})
                assert [r async for r in saver.alist(root)] == saved[::-1]
                await saver.conn.execute(
                    "CREATE TRIGGER refuse BEFORE DELETE ON checkpoints "
                    "BEGIN SELECT RAISE(ABORT, 'trim refused'); END"
                )
                with pytest.raises(sqlite3.IntegrityError, match="trim refused"):
                    await saver.aput(cfg, cp, {}, {})
                assert [r async for r in saver.alist(root)] == saved[::-1]
                await saver.conn.execute("DROP TRIGGER refuse")
            cfg = await saver.aput(cfg, cp, {}, {})
            await saver.aput_writes(cfg, [("result", i)], "task")
            saved.append(await saver.aget_tuple(cfg))
        assert [r async for r in saver.alist(root)] == saved[:0:-1]
        assert await _rows(saver, "chat") == 2
        assert len(await saver.conn.execute_fetchall("SELECT * FROM writes")) == 2


async def test_sync_graph_put_also_publishes_only_references(tmp_path):
    import asyncio

    from langgraph.checkpoint.base import empty_checkpoint

    cfg = {"configurable": {"thread_id": "sync", "checkpoint_ns": ""}}
    checkpoint = empty_checkpoint()
    checkpoint["channel_values"]["messages"] = [HumanMessage("synchronous", id="a")]
    async with CheckpointConversations.open(tmp_path / "original.db") as saver:
        with pytest.raises(asyncio.InvalidStateError):
            saver.put(cfg, checkpoint, {}, {})
        saved = await asyncio.to_thread(saver.put, cfg, checkpoint, {}, {})
        row = await asyncio.to_thread(saver.get_tuple, saved)
        assert row.checkpoint == checkpoint
        rows = await saver.conn.execute_fetchall("SELECT type, checkpoint FROM checkpoints")
        ((kind, raw),) = rows
        stored = saver.serde.loads_typed((kind, raw))
        assert stored["message_ranges"] == [[1, 2]]
        assert "messages" not in stored["channel_values"]

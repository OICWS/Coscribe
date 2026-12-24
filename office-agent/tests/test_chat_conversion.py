"""Use disposable LangGraph databases for the first-start import."""

import asyncio
import sqlite3
from contextlib import closing
from unittest.mock import patch

import pytest

pytest.importorskip("langgraph")
from langchain_core.messages import HumanMessage
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.graph import START, MessagesState, StateGraph
from langgraph.types import Command, interrupt

from coscribe.runtime_lg import chat_conversion as conversion
from coscribe.runtime_lg import checkpoint_store
from coscribe.runtime_lg.chat_conversion import open_chat_store

from .test_chat_store import child, config, finished, messages, put


def snapshot(src):
    with closing(sqlite3.connect(src)) as db:
        return list(db.iterdump())


async def test_conversion_preserves_epochs_forks_namespaces_and_runs(tmp_path):
    src = tmp_path / "runtime_lg_checkpoints.sqlite"
    original = HumanMessage("a", id="1")
    edit = HumanMessage("edited", id="1")
    more = HumanMessage("b", id="2")
    compacted = HumanMessage("summary", id="3")
    expected = {}
    async with AsyncSqliteSaver.from_conn_string(str(src)) as old:
        for thread in ("chat", "fork", "scheduled-job", "job~step"):
            for ns in ("", "nested"):
                cfg = config(thread, ns)
                points = []
                for seq in (
                    [original],
                    [original, more],
                    [edit],
                    [compacted],
                    [compacted, more],
                    [],
                ):
                    cfg = await put(old, seq, cfg)
                    await old.aput_writes(
                        cfg, [("result", b"\x00"), ("messages", seq)], "task", "path"
                    )
                    points.append(await old.aget_tuple(cfg))
                # The earlier edit and compaction boundaries plus the last two.
                if not ns and thread in {"chat", "fork"}:
                    points = [points[i] for i in [1, 2, 4, 5]]
                expected[thread, ns] = points[::-1]
    before = snapshot(src)
    async with open_chat_store(src) as saver:
        for key, wanted in expected.items():
            assert [r async for r in saver.alist(config(*key))] == wanted
            await put(saver, [more], wanted[0].config)
            assert await messages(saver, config(*key)) == [more]
        await saver.adelete_thread("fork")
    async with open_chat_store(src) as saver:
        assert await saver.aget_tuple(config("fork")) is None
        assert await messages(saver, config("chat")) == [more]
    assert snapshot(src) == before


@pytest.mark.parametrize("legacy", [True, False])
async def test_parallel_result_survives_restart_and_approval(tmp_path, legacy):
    src = tmp_path / "old.db"
    calls = []

    def agent(saver):
        def complete(_state):
            calls.append("sent")
            return {"messages": [HumanMessage("done", id="done")]}

        def ask(_state):
            answer = interrupt({"approve": "write"})
            return {"messages": [HumanMessage(answer, id="answer")]}

        graph = StateGraph(MessagesState)
        graph.add_node("send", complete)
        graph.add_node("approval", ask)
        graph.add_edge(START, "send")
        graph.add_edge(START, "approval")
        return graph.compile(checkpointer=saver)

    cfg = config("scheduled-job")
    first = AsyncSqliteSaver.from_conn_string(str(src)) if legacy else open_chat_store(src)
    async with first as saver:
        graph = agent(saver)
        await graph.ainvoke({"messages": [HumanMessage("start")]}, cfg)
        waiting = await graph.aget_state(cfg)
        assert waiting.interrupts[0].value == {"approve": "write"}
        assert calls == ["sent"]
    async with open_chat_store(src) as saver:
        graph = agent(saver)
        restored = await graph.aget_state(cfg)
        assert restored.interrupts == waiting.interrupts
        assert restored.values == waiting.values
        result = await graph.ainvoke(Command(resume="yes"), cfg)
        assert sorted(m.content for m in result["messages"]) == ["done", "start", "yes"]
        assert calls == ["sent"]


async def test_bad_thread_isolated_and_original_locked(tmp_path, caplog):
    src = tmp_path / "old.db"
    async with AsyncSqliteSaver.from_conn_string(str(src)) as old:
        for t in ("bad", "good"):
            await put(old, [HumanMessage("1")], config(t))
            await put(old, [HumanMessage("2")], config(t))
    before = snapshot(src)
    restore = conversion.restore

    def compare(*args):
        with (
            closing(sqlite3.connect(src, timeout=0)) as rival,
            pytest.raises(sqlite3.OperationalError, match="locked"),
        ):
            rival.execute("BEGIN IMMEDIATE")
        result = restore(*args)
        if args[3] == "bad" and result["channel_values"]["messages"][0].content == "2":
            result["channel_values"]["messages"] = []
        return result

    with patch.object(conversion, "restore", compare):
        async with open_chat_store(src) as saver:
            assert await saver.aget_tuple(config("bad")) is None
            assert await messages(saver, config("good")) == [HumanMessage("2")]
    assert "Cannot convert bad" in caplog.text
    assert str(src) in caplog.text
    assert snapshot(src) == before


async def test_space_before_creation_and_before_resume(tmp_path, monkeypatch):
    src = tmp_path / "old.db"
    async with AsyncSqliteSaver.from_conn_string(str(src)) as old:
        await put(old, [HumanMessage("start")])
    before = snapshot(src)
    needed = src.stat().st_size + checkpoint_store.START_RESERVE
    monkeypatch.setattr(checkpoint_store, "free_space", lambda _: needed - 1)
    with pytest.raises(OSError, match=f"{needed:,}"):
        async with open_chat_store(src):
            pytest.fail("should have stopped")
    assert not (tmp_path / "chats" / "runtime_lg_checkpoints.sqlite").exists()
    assert not (tmp_path / "chats").exists()
    assert snapshot(src) == before


def _die_in_conversion(src):
    import os

    copy = conversion._copy
    calls = 0

    def kill(*args):
        nonlocal calls
        copy(*args)
        calls += 1
        if calls == 2:
            os._exit(34)

    async def run():
        with patch.object(conversion, "_copy", kill):
            async with open_chat_store(src):
                pytest.fail("conversion finished")

    asyncio.run(run())


async def test_resumes_within_thread(tmp_path):
    src = tmp_path / "old.db"
    cfg = config("run~one")
    async with AsyncSqliteSaver.from_conn_string(str(src)) as old:
        for i in range(5):
            cfg = await put(old, [HumanMessage(str(i))], cfg)
            await old.aput_writes(cfg, [("x", i)], "task")
        expected = [row async for row in old.alist(config("run~one"))]
    before = snapshot(src)
    finished(child(_die_in_conversion, src), 34)
    with closing(sqlite3.connect(tmp_path / "chats" / "runtime_lg_checkpoints.sqlite")) as db:
        assert db.execute("SELECT count(*) FROM checkpoints").fetchone() == (1,)
        assert db.execute("SELECT id FROM progress").fetchone() == (expected[-1].checkpoint["id"],)
    with patch.object(conversion, "_copy", wraps=conversion._copy) as copy:
        async with open_chat_store(src) as s:
            assert copy.call_count == 4
            assert [r async for r in s.alist(config("run~one"))] == expected
    assert snapshot(src) == before


@pytest.mark.parametrize("link", ["file", "folder", "hard"])
async def test_index_cannot_point_back_to_original(tmp_path, link):
    src = tmp_path / "runtime_lg_checkpoints.sqlite"
    async with AsyncSqliteSaver.from_conn_string(str(src)) as old:
        await put(old, [HumanMessage("start")])
    before = snapshot(src)
    folder = tmp_path / "chats"
    try:
        if link == "folder":
            folder.symlink_to(tmp_path, target_is_directory=True)
        else:
            folder.mkdir()
            index = folder / src.name
            if link == "file":
                index.symlink_to(src)
            else:
                index.hardlink_to(src)
    except OSError:
        pytest.skip("links unavailable")
    with pytest.raises(ValueError, match="Linked chat"):
        async with open_chat_store(src):
            pytest.fail("the original must never become the index")
    assert snapshot(src) == before


@pytest.mark.parametrize("change", ["delete", "rewrite", "write", "missing"])
async def test_resuming_never_publishes_stale_checkpoints_or_effects(tmp_path, change):
    src = tmp_path / "old.db"
    cfg = config("scheduled-a")
    other = config("scheduled-b")
    async with AsyncSqliteSaver.from_conn_string(str(src)) as old:
        first = await put(old, [HumanMessage("before")], cfg)
        await old.aput_writes(first, [("effect", "before")], "task")
        await put(old, [HumanMessage("later")], first)
        await put(old, [HumanMessage("sibling")], other)
    finished(child(_die_in_conversion, src), 34)
    if change == "missing":
        src.rename(tmp_path / "away.db")
        with pytest.raises(OSError, match="original"):
            async with open_chat_store(src):
                pytest.fail("must not publish partial conversion")
        return
    async with AsyncSqliteSaver.from_conn_string(str(src)) as old:
        if change == "delete":
            await old.adelete_thread("scheduled-a")
        elif change == "rewrite":
            await old.adelete_thread("scheduled-a")
            await put(old, [HumanMessage("replacement")], cfg)
        else:
            await old.aput_writes(first, [("effect", "added")], "another-task")
        expected = [r async for r in old.alist(cfg)]
        sibling = await old.aget_tuple(other)
    before = snapshot(src)
    async with open_chat_store(src) as saver:
        assert [r async for r in saver.alist(cfg)] == expected
        assert await saver.aget_tuple(other) == sibling
        if change == "delete":
            assert await saver.aget_tuple(cfg) is None
            assert not await saver.conn.execute_fetchall(
                "SELECT * FROM writes WHERE thread_id='scheduled-a'"
            )
    assert snapshot(src) == before


@pytest.mark.parametrize("legacy", [False, True])
async def test_nan_in_artifact_and_metadata_survives_reopen(tmp_path, legacy):
    import math

    from langchain_core.messages import ToolMessage

    src = tmp_path / "old.db"
    first = AsyncSqliteSaver.from_conn_string(str(src)) if legacy else open_chat_store(src)
    chat = [HumanMessage(str(i), id=str(i)) for i in range(100)]
    chat.append(
        ToolMessage(
            "value",
            tool_call_id="call",
            id="result",
            artifact={"v": float("nan")},
            response_metadata={"nested": [float("nan")]},
        )
    )
    async with first as saver:
        await put(saver, chat)
    before = snapshot(src) if legacy else None
    async with open_chat_store(src) as saver:
        restored = await messages(saver)
        assert restored[:-1] == chat[:-1]
        assert restored[-1].id == "result"
        assert math.isnan(restored[-1].artifact["v"])
        assert math.isnan(restored[-1].response_metadata["nested"][0])
    if legacy:
        assert snapshot(src) == before


async def test_only_live_pages_count_towards_conversion_space(tmp_path, monkeypatch):
    src = tmp_path / "old.db"
    async with AsyncSqliteSaver.from_conn_string(str(src)) as old:
        await put(old, [HumanMessage("kept")])
        await put(old, [HumanMessage("x" * 1_000_000)], config("removed"))
        await old.adelete_thread("removed")
    with closing(sqlite3.connect(src)) as db:
        pages = db.execute("PRAGMA freelist_count").fetchone()[0]
        size = db.execute("PRAGMA page_size").fetchone()[0]
    assert pages > 100
    before = snapshot(src)
    available = checkpoint_store.START_RESERVE + src.stat().st_size - pages * size
    monkeypatch.setattr(checkpoint_store, "free_space", lambda _: available)
    async with open_chat_store(src) as saver:
        assert (await messages(saver))[0].content == "kept"
    assert snapshot(src) == before

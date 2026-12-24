"""Only committed references publish messages, including after process death."""

import asyncio
import errno
import json
import multiprocessing
import os
import sqlite3
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

pytest.importorskip("langgraph")
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.checkpoint.base import empty_checkpoint

from coscribe.runtime_lg import chat_store, checkpoint_store
from coscribe.runtime_lg.chat_conversion import open_chat_store


def config(thread="t", ns=""):
    return {"configurable": {"thread_id": thread, "checkpoint_ns": ns}}


async def put(saver, messages, cfg=None):
    cp = empty_checkpoint()
    cp["channel_values"] = {"other": 17, "messages": messages}
    return await saver.aput(cfg or config(), cp, {"step": 3}, {})


async def messages(saver, cfg=None):
    return (await saver.aget_tuple(cfg or config())).checkpoint["channel_values"]["messages"]


def lines(folder):
    return [
        json.loads(x) for x in next((folder / "chats").glob("*.jsonl")).read_bytes().splitlines()
    ]


async def test_round_trip_edits_and_rewinds(tmp_path):
    photo = HumanMessage(
        [{"type": "image_url", "image_url": {"url": "data:image/png;base64,AA=="}}],
        id="1",
        response_metadata={"nested": [1]},
    )
    answer = AIMessage("你好\na", id="2")
    result = ToolMessage("result", tool_call_id="c", id="3", artifact=b"\x00\x80")
    text = HumanMessage("lone \ud800", id="4")
    src = tmp_path / "old.db"
    async with open_chat_store(src) as s:
        await put(s, [])
        assert not list((tmp_path / "chats").glob("*.jsonl"))
        with patch.object(chat_store, "_encode", wraps=chat_store._encode) as pack:
            first = await put(s, [photo, answer])
            second = await put(s, [photo, answer, result, text], first)
            assert pack.call_count == 4
            assert await messages(s) == [photo, answer, result, text]
            photo.response_metadata["nested"][0] = 2
            edited = await put(s, [photo, answer, result, text], second)
            assert pack.call_count == 5
        assert (await messages(s, first))[0].response_metadata == {"nested": [1]}
        assert (await messages(s, edited))[0] == photo
        await put(s, [answer], edited)
        await put(s, [])
        await put(s, [answer])
        rows = lines(tmp_path)
        assert rows[0] == {"thread": "t", "version": 1}
        assert [row["n"] for row in rows if "n" in row] == [1, 2, 3, 4, 5]
        assert rows[2]["message"]["data"]["content"] == answer.content
        assert "packed" in rows[3]
        assert [r["ranges"] for r in rows if "ranges" in r] == [
            [[5, 6], [2, 5]],
            [[2, 3]],
            [],
            [[2, 3]],
        ]
        for kind, blob in await s.conn.execute_fetchall("SELECT type,checkpoint FROM checkpoints"):
            assert s.serde.loads_typed((kind, blob))["channel_values"] == {"other": 17}
    assert not src.exists()
    async with open_chat_store(src) as s:
        assert await messages(s) == [answer]
        history = [r async for r in s.alist(config(), filter={"step": 3})]
        assert len(history) == 7
        assert history[3].parent_config == second
        assert history[3].checkpoint["channel_values"]["messages"] == [photo, answer, result, text]


@pytest.mark.parametrize("damage", ["file", "header", "body", "index", "short", "name"])
async def test_never_reads_a_prefix(tmp_path, damage):
    async with open_chat_store(tmp_path / "old.db") as s:
        await put(s, [HumanMessage("first"), HumanMessage("last")])
        path = next((tmp_path / "chats").glob("*.jsonl"))
        if damage == "file":
            path.unlink()
        elif damage == "header":
            path.write_bytes(path.read_bytes().replace(b'"t"', b'"u"'))
        elif damage == "body":
            path.write_bytes(path.read_bytes().replace(b"last", b"lost"))
        elif damage == "short":
            path.write_bytes(path.read_bytes()[:-1])
            with pytest.raises(ValueError):
                await put(s, [HumanMessage("next")])
        else:
            await s.conn.execute(
                "DELETE FROM lines WHERE n=2"
                if damage == "index"
                else "UPDATE files SET name='../other.jsonl'"
            )
            await s.conn.commit()
        with pytest.raises((ValueError, FileNotFoundError)):
            await messages(s)


async def test_unindexed_file_and_pending_delete(tmp_path, caplog):
    src = tmp_path / "old.db"
    cfg = config("../CON:TeSt")
    async with open_chat_store(src) as s:
        await put(s, [HumanMessage("one")], cfg)
        folder = tmp_path / "chats"
        stale = next(folder.glob("*.jsonl"))
        orphan = folder / "unknown.jsonl"
        orphan.write_bytes(b"unpublished")
        with patch.object(Path, "unlink", side_effect=PermissionError):
            await s.adelete_thread("../CON:TeSt")
        assert stale.exists() and await s.aget_tuple(cfg) is None
        await put(s, [HumanMessage("two")], cfg)
        await put(s, [HumanMessage("three")], config("../con:test"))
        assert len(list(folder.glob("*.jsonl"))) == 4
    async with open_chat_store(src) as s:
        assert not stale.exists()
        assert orphan.read_bytes() == b"unpublished" and orphan.name in caplog.text
        assert await messages(s, cfg) == [HumanMessage("two")]
        assert await messages(s, config("../con:test")) == [HumanMessage("three")]


async def test_reserves_apply_before_append(tmp_path, monkeypatch):
    async with open_chat_store(tmp_path / "old.db") as s:
        for amount in (1023, 511, 127):
            monkeypatch.setattr(checkpoint_store, "free_space", lambda _, n=amount: n * 1024**2)
            assert checkpoint_store.short_of_start(s) == amount * 1024**2
            if amount < 512:
                with pytest.raises(checkpoint_store.LowDiskSpace):
                    await put(s, [HumanMessage("no")])
        assert not list((tmp_path / "chats").glob("*.jsonl"))


class Full(sqlite3.Connection):
    def __exit__(self, *args):
        if self.in_transaction:
            self.rollback()
            exc = sqlite3.OperationalError("database or disk is full")
            exc.sqlite_errorcode = sqlite3.SQLITE_FULL
            raise exc
        return super().__exit__(*args)


@pytest.mark.parametrize("stage", ["append", "commit"])
async def test_disk_full_loses_only_one_step(tmp_path, stage):
    connect = sqlite3.connect
    async with open_chat_store(tmp_path / "old.db") as s:
        a, b, c = map(HumanMessage, ["a", "b", "c"])
        await put(s, [a])
        fault = (
            patch.object(os, "fsync", side_effect=OSError(errno.ENOSPC, "disk full"))
            if stage == "append"
            else patch.object(sqlite3, "connect", lambda p: connect(p, factory=Full))
        )
        with fault, pytest.raises((OSError, sqlite3.OperationalError)) as err:
            await put(s, [a, b])
        if stage == "commit":
            assert err.value.sqlite_errorcode == sqlite3.SQLITE_FULL
        assert await messages(s) == [a]
        await put(s, [a, c, b])
        assert await messages(s) == [a, c, b]
        assert [r["n"] for r in lines(tmp_path) if "n" in r] == [1, 2, 2, 3]


def _crash(path, stage):
    async def run():
        async with open_chat_store(path) as s:
            real_open = chat_store._open
            real_sync = os.fsync
            connect = sqlite3.connect

            def opened(file, mode):
                stream = real_open(file, mode)
                if stage == "before":
                    os._exit(33)
                if stage == "middle":
                    write = stream.write

                    def tear(data):
                        write(data[:10])
                        stream.flush()
                        os._exit(33)

                    stream.write = tear
                return stream

            def sync(fd):
                if stage == "append":
                    os._exit(33)
                real_sync(fd)
                if stage == "sync":
                    os._exit(33)

            def traced(file):
                db = connect(file)

                def stop(sql):
                    if stage == "commit" and sql == "COMMIT":
                        os._exit(33)

                db.set_trace_callback(stop)
                return db

            with (
                patch.object(chat_store, "_open", opened),
                patch.object(os, "fsync", sync),
                patch.object(sqlite3, "connect", traced),
            ):
                await put(s, [HumanMessage("a"), HumanMessage("b")])
            if stage == "after":
                os._exit(33)

    asyncio.run(run())


def child(target, *args):
    process = multiprocessing.get_context("spawn").Process(target=target, args=args)
    process.start()
    return process


def finished(process, code=0):
    process.join(45)
    if process.is_alive():
        process.kill()
        process.join()
        pytest.fail("child did not finish")
    assert process.exitcode == code


@pytest.mark.parametrize("stage", ["before", "middle", "append", "sync", "commit", "after"])
async def test_process_death(tmp_path, stage):
    path = tmp_path / "old.db"
    a, b, c = map(HumanMessage, ["a", "b", "c"])
    async with open_chat_store(path) as s:
        await put(s, [a])
    finished(child(_crash, path, stage), 33)
    expected = [a, b] if stage == "after" else [a]
    async with open_chat_store(path) as s:
        assert await messages(s) == expected
        await put(s, [*expected, c])
        assert await messages(s) == [*expected, c]
        if stage == "middle":
            raw = next((tmp_path / "chats").glob("*.jsonl")).read_bytes().splitlines()
            assert len(raw[2]) == 10 and json.loads(raw[3])["n"] == 2


def _writer(src, prefix, barrier):
    async def run():
        async with open_chat_store(src) as s:
            barrier.wait(30)
            for i in range(6):
                for thread in ("scheduled-shared", prefix + "~run"):
                    await put(s, [HumanMessage(f"{prefix}{i}")], config(thread, "child"))

    asyncio.run(run())


async def test_two_processes(tmp_path):
    src = tmp_path / "old.db"
    async with open_chat_store(src):
        pass
    barrier = multiprocessing.get_context("spawn").Barrier(2)
    jobs = [child(_writer, src, k, barrier) for k in "AB"]
    for proc in jobs:
        finished(proc)
    async with open_chat_store(src) as s:
        for thread, prefixes in (("scheduled-shared", "AB"), ("A~run", "A"), ("B~run", "B")):
            texts = [
                r.checkpoint["channel_values"]["messages"][0].content
                async for r in s.alist(config(thread, "child"))
            ]
            assert sorted(texts) == [f"{p}{i}" for p in prefixes for i in range(6)]


def _lock(path, ready, done):
    import ctypes
    from ctypes import wintypes

    create = ctypes.windll.kernel32.CreateFileW
    create.restype = wintypes.HANDLE
    handle = create(str(path), 0x80000000, 0, None, 3, 0, None)
    assert handle != wintypes.HANDLE(-1).value
    ready.set()
    assert done.wait(45)


@pytest.mark.skipif(sys.platform != "win32", reason="Win32 share mode")
async def test_windows_lock(tmp_path):
    src = tmp_path / "old.db"
    ctx = multiprocessing.get_context("spawn")
    ready, done = ctx.Event(), ctx.Event()
    async with open_chat_store(src) as s:
        await put(s, [HumanMessage("a")])
        path = next((tmp_path / "chats").glob("*.jsonl"))
        proc = child(_lock, path, ready, done)
        try:
            assert ready.wait(30)
            with pytest.raises(PermissionError):
                await put(s, [HumanMessage("b")])
            assert len(await s.conn.execute_fetchall("SELECT * FROM checkpoints")) == 1
            await s.adelete_thread("t")
            assert path.exists() and await s.aget_tuple(config()) is None
        finally:
            done.set()
            finished(proc)
    async with open_chat_store(src):
        assert not path.exists()


async def test_compaction_metadata_keeps_tuples_on_disk(tmp_path):
    src = tmp_path / "original.sqlite"
    summary = HumanMessage(
        "summary",
        additional_kwargs={"lc_source": "summarization"},
        response_metadata={
            "coscribe_summary_inputs": [("workspace", "big.txt", None), None],
            "nested": [(1, (2, 3))],
        },
    )
    async with open_chat_store(src) as saver:
        await put(saver, [summary])
    async with open_chat_store(src) as saver:
        assert await messages(saver) == [summary]
        assert "packed" in lines(tmp_path)[1]


async def test_alternating_threads_reuse_bounded_independent_snapshots(tmp_path):
    async with open_chat_store(tmp_path / "old.db") as saver:
        a, b = HumanMessage("a", id="same"), HumanMessage("b", id="same")
        with patch.object(chat_store, "_encode", wraps=chat_store._encode) as pack:
            for _ in range(3):
                await put(saver, [a], config("a"))
                await put(saver, [b], config("b"))
            assert pack.call_count == 2
            a.content = "edited"
            await put(saver, [a], config("a"))
            assert pack.call_count == 3
            for i in range(6):
                await put(saver, [b], config(str(i)))
            assert len(saver.log.cache) <= 4
            await put(saver, [a], config("a"))
            assert pack.call_count == 10
        assert await messages(saver, config("a")) == [a]
        assert await messages(saver, config("b")) == [b]


def test_nan_does_not_mask_other_round_trip_changes():
    assert not chat_store.same({"items": [float("nan"), 1]}, {"items": [float("nan"), 2]})
    assert not chat_store.same([float("nan")], (float("nan"),))


async def test_an_oversized_chat_is_not_cached(tmp_path):
    async with open_chat_store(tmp_path / "old.db") as saver:
        await put(saver, [HumanMessage("x" * (8 * 1024**2))])
        assert not saver.log.cache
        assert len((await messages(saver))[0].content) == 8 * 1024**2


async def test_list_conversations_skips_only_the_unreadable_transcript(tmp_path):
    from coscribe.runtime_lg import CheckpointConversations
    from coscribe.tools import build_conversation_tools

    async with open_chat_store(tmp_path / "old.db") as saver:
        for thread in ("bad", "good"):
            await put(saver, [HumanMessage("hello")], config(thread))
        path = next((tmp_path / "chats").glob("bad-*.jsonl"))
        intact = path.read_bytes()
        path.unlink()
        tools = build_conversation_tools("current", tmp_path, CheckpointConversations(saver))
        listing = next(t for t in tools if t.__name__ == "ListConversations")
        assert [item["id"] for item in await listing()] == ["good"]
        path.write_bytes(intact)
        assert {item["id"] for item in await listing()} == {"bad", "good"}

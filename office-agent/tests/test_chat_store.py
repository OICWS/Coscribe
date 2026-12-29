"""Only committed references publish messages, including after process death."""

import asyncio
import errno
import json
import math
import multiprocessing
import os
import sqlite3
import sys
import threading
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import pytest

pytest.importorskip("langgraph")
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.checkpoint.base import empty_checkpoint
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.graph import START, MessagesState, StateGraph
from langgraph.types import Command, interrupt

from coscribe.runtime_lg import (
    CheckpointConversations,
    answer_every_tool_call,
    chat_store,
    checkpoint_store,
)
from coscribe.runtime_lg.chat_store import open_chat_store
from coscribe.state_files import UnreadableChat
from coscribe.tools import WorkspaceScope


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


async def test_stored_pages_read_exact_windows_on_reopen(tmp_path):
    history = [
        cls("same", id=f"{role}{i}")
        for i in range(1000)
        for role, cls in [("q", HumanMessage), ("a", AIMessage)]
    ]
    async with open_chat_store(tmp_path) as saver:
        saved = await put(saver, history)
    async with open_chat_store(tmp_path) as saver:
        scope = WorkspaceScope(tmp_path)
        source = CheckpointConversations(saver, lambda _: scope)
        pages = source.stored_pages("t", limit=40)
        with patch.object(chat_store, "_read", wraps=chat_store._read) as read:
            for stop in (2000, 1960):
                page = await anext(pages)
                assert [c.args[2][0] for c in read.call_args_list] == list(
                    range(stop, stop - 40, -1)
                )
                read.reset_mock()
                assert page.checkpoint_id == saved["configurable"]["checkpoint_id"]
                assert (page.start, page.stop, page.total) == (stop - 40, stop, 2000)
                assert page.has_more and page.transcript.updated_at
                assert [m.id for m in page.transcript.messages] == [
                    m.id for m in history[stop - 40 : stop]
                ]
                assert not saver.reader.in_transaction and not saver.lock.locked()
        await pages.aclose()
        assert [m.id for m in await messages(saver)] == [m.id for m in history]


async def test_stored_offsets_follow_logical_order_and_refresh_scope_per_page(tmp_path):
    scope = WorkspaceScope(tmp_path)
    scopes = iter([scope, None, scope])
    summary = HumanMessage(
        "summary",
        id="s",
        additional_kwargs={"lc_source": "summarization"},
        response_metadata={"coscribe_summary_inputs": []},
    )
    steer = HumanMessage("note", id="n", additional_kwargs={"coscribe_steer": True})
    earlier = [HumanMessage("same", id="1"), AIMessage("reply", id="2")]
    latest = [HumanMessage("same", id="3"), steer, AIMessage("reply", id="4")]
    async with open_chat_store(tmp_path) as saver:
        await put(saver, [*earlier, *latest])
        latest[0] = HumanMessage("edited", id="3")
        await put(saver, [summary, *earlier, *latest])
        source = CheckpointConversations(saver, lambda _: next(scopes))
        pages = [p async for p in source.stored_pages("t", limit=2)]
        assert [(p.start, p.stop, p.total) for p in pages] == [(3, 6, 6), (1, 3, 6), (0, 1, 6)]
        assert not pages[-1].has_more
        assert [p.transcript.messages for p in pages] == [latest, [], [summary]]
        assert await messages(saver) == [summary, *earlier, *latest]


@pytest.mark.parametrize("change", ["append", "replace", "recreate", "pending"])
async def test_stored_pages_require_the_same_current_checkpoint(tmp_path, change):
    async with open_chat_store(tmp_path) as saver, open_chat_store(tmp_path) as other:
        saved = await put(saver, [HumanMessage("a", id="a"), HumanMessage("b", id="b")])
        source = CheckpointConversations(saver, lambda _: WorkspaceScope(tmp_path))
        pages = source.stored_pages("t", limit=1)
        assert (await anext(pages)).has_more
        if change == "pending":
            await other.aput_writes(saved, [("messages", [HumanMessage("update", id="a")])], "task")
        elif change == "append":
            await put(other, [*(await messages(other)), HumanMessage("c", id="c")])
        else:
            cp = (await other.aget_tuple(saved)).checkpoint
            if change == "recreate":
                await other.adelete_thread("t")
            else:
                cp["channel_values"]["messages"][0] = HumanMessage("edit", id="a")
            await other.aput(config(), cp, {"step": 3}, {})
        with patch.object(chat_store, "_read", wraps=chat_store._read) as read:
            with pytest.raises(CheckpointConversations.FullHistoryRequired):
                await anext(pages)
            read.assert_not_called()
        assert not saver.reader.in_transaction
        if change == "pending":
            assert (await saver.aget_tuple(saved)).pending_writes == [
                ("task", "messages", [HumanMessage("update", id="a")])
            ]


async def test_display_distinguishes_no_snapshot_from_an_indexed_empty_epoch(tmp_path):
    async with open_chat_store(tmp_path) as saver:
        source = CheckpointConversations(saver, lambda _: WorkspaceScope(tmp_path))
        with pytest.raises(CheckpointConversations.FullHistoryRequired):
            await anext(source.stored_pages("t", limit=2))
        with pytest.raises(ValueError):
            await anext(source.stored_pages("t", limit=True))
        await put(saver, [])
        await put(saver, [HumanMessage("nested")], config("t", "child"))
        with pytest.raises(CheckpointConversations.FullHistoryRequired):
            await anext(CheckpointConversations(saver).stored_pages("t", limit=2))
        [page] = [p async for p in source.stored_pages("t", limit=2)]
        assert (page.start, page.stop, page.total) == (0, 0, 0)
        assert page.transcript.messages == [] and not page.has_more


async def test_inline_legacy_checkpoint_still_requires_the_full_reader(tmp_path):
    folder = tmp_path / "chats"
    folder.mkdir()
    database = folder / "runtime_lg_checkpoints.sqlite"
    original = [HumanMessage("older", id="1"), AIMessage("answer", id="2")]
    async with AsyncSqliteSaver.from_conn_string(str(database)) as old:
        await put(old, original)
    async with open_chat_store(tmp_path) as saver:
        source = CheckpointConversations(saver, lambda _: WorkspaceScope(tmp_path))
        with pytest.raises(CheckpointConversations.FullHistoryRequired):
            await anext(source.stored_pages("t", limit=1))
        assert await messages(saver) == original
        assert not list(folder.glob("*.jsonl"))


async def test_page_reads_only_its_own_indexed_lines_on_reopen(tmp_path, monkeypatch):
    history = [
        m
        for i in range(1000)
        for m in (HumanMessage("same", id=f"q{i}"), AIMessage("same", id=f"a{i}"))
    ]
    async with open_chat_store(tmp_path) as saver:
        saved = await put(saver, history)

    reads = []
    open_file = chat_store._open

    def tracked(path, mode, **options):
        assert options.get("buffering") == 0
        stream = open_file(path, mode, **options)
        read = stream.read

        def record(size=-1):
            reads.append((stream.tell(), size))
            return read(size)

        stream.read = record
        return stream

    async with open_chat_store(tmp_path) as saver:
        index = await saver.conn.execute_fetchall("SELECT pos,size FROM lines ORDER BY n")
        header = (0, index[0][0])
        monkeypatch.setattr(chat_store, "_open", tracked)
        for _ in range(2):
            pages = chat_store.message_pages(saver, config(), limit=40)
            for end in (2000, 1960):
                reads.clear()
                page = await anext(pages)
                assert reads == [header, *reversed(index[end - 40 : end])]
                assert page.messages == history[end - 40 : end]
                assert page.checkpoint_id == saved["configurable"]["checkpoint_id"]
                assert page.has_more and not page.pending_writes
            await pages.aclose()
        monkeypatch.setattr(chat_store, "_open", open_file)
        assert await messages(saver) == history


async def test_page_keeps_oversized_turn_and_steer_across_ranges(tmp_path):
    first = HumanMessage("first", id="a")
    call = AIMessage("", id="b", tool_calls=[{"name": "Read", "args": {}, "id": "c"}])
    result = ToolMessage("ok", tool_call_id="c", id="d")
    steer = HumanMessage("note", id="e", additional_kwargs={"coscribe_steer": True})
    reply = AIMessage("done", id="f")
    turn = [HumanMessage("edit", id="q"), call, result, steer, reply]
    async with open_chat_store(tmp_path) as saver:
        await put(saver, [first, HumanMessage("old", id="q"), call, result, steer, reply])
        saved = await put(saver, [first, *turn])
        await put(saver, [HumanMessage("next", id="g")])
    async with open_chat_store(tmp_path) as saver:
        pages = chat_store.message_pages(saver, saved, limit=2)
        newest = await anext(pages)
        assert newest.messages == turn and newest.has_more
        previous = await anext(pages)
        assert previous.messages == [first] and not previous.has_more
        assert await anext(pages, None) is None


async def test_page_pins_compacted_checkpoint_without_consuming_writes(tmp_path):
    note = HumanMessage(
        "summary",
        id="note",
        additional_kwargs={"lc_source": "summarization"},
        response_metadata={"coscribe_summary_inputs": [("workspace", "input", None)]},
    )
    kept = [HumanMessage("retained", id="1"), AIMessage("answer", id="2")]
    latest = [HumanMessage("new", id="3"), AIMessage("answer", id="4")]
    async with open_chat_store(tmp_path) as saver:
        original = await put(saver, [HumanMessage("before", id="0"), *kept])
        saved = await put(saver, [note, *kept, *latest], original)
        await saver.aput_writes(saved, [("messages", [HumanMessage("pending")])], "task")
    async with open_chat_store(tmp_path) as saver:
        pages = chat_store.message_pages(saver, config(), limit=2)
        with patch.object(saver.serde, "loads_typed", wraps=saver.serde.loads_typed) as decode:
            page = await anext(pages)
            # Only the packed checkpoint. Pending messages stay in SQLite until recovery.
            assert decode.call_count == 1
        assert page.pending_writes and page.messages == latest
        await put(saver, [], saved)
        assert (await anext(pages)).messages == kept
        assert (await anext(pages)).messages == [note]
        assert await anext(pages, None) is None
        assert (await saver.aget_tuple(saved)).pending_writes == [
            ("task", "messages", [HumanMessage("pending")])
        ]
        assert await messages(saver, saved) == [note, *kept, *latest]
        assert (await anext(chat_store.message_pages(saver, original, limit=10))).messages == [
            HumanMessage("before", id="0"),
            *kept,
        ]
        assert (await anext(chat_store.message_pages(saver, config(), limit=2))).messages == []


async def test_invalid_page_request_never_falls_back_to_latest(tmp_path):
    async with open_chat_store(tmp_path) as saver:
        assert await anext(chat_store.message_pages(saver, config(), limit=2), None) is None
        await put(saver, [HumanMessage("latest")])
        nested = await put(saver, [HumanMessage("nested")], config("t", "child"))
        page = await anext(chat_store.message_pages(saver, config("t", "child"), limit=1))
        assert page.messages == [HumanMessage("nested")]
        other = await put(saver, [HumanMessage("other")], config("other"))
        with patch.object(chat_store, "_read", wraps=chat_store._read) as read:
            for bad in (None, {}, {"configurable": []}, config(""), config(1), config("t", [])):
                with pytest.raises(ValueError):
                    await anext(chat_store.message_pages(saver, bad, limit=2))
            for bad in (0, -1, True, 1.5, "1", None):
                with pytest.raises(ValueError):
                    await anext(chat_store.message_pages(saver, config(), limit=bad))
            for bad in (
                "",
                None,
                False,
                1,
                [],
                "unknown",
                other["configurable"]["checkpoint_id"],
                nested["configurable"]["checkpoint_id"],
            ):
                cfg = config()
                cfg["configurable"]["checkpoint_id"] = bad
                with pytest.raises(ValueError):
                    await anext(chat_store.message_pages(saver, cfg, limit=2))
            read.assert_not_called()
        assert await messages(saver) == [HumanMessage("latest")]


async def test_page_distinguishes_empty_checkpoint_from_damaged_ranges(tmp_path):
    async with open_chat_store(tmp_path) as saver:
        cp = empty_checkpoint()
        await saver.aput(config(), cp, {"step": 0}, {})
        pages = chat_store.message_pages(saver, config(), limit=2)
        assert (await anext(pages)).messages == []
        assert await anext(pages, None) is None
        await put(saver, [HumanMessage("first"), HumanMessage("last")])
        kind, blob = (
            await saver.conn.execute_fetchall(
                "SELECT type,checkpoint FROM checkpoints ORDER BY checkpoint_id DESC LIMIT 1"
            )
        )[0]
        stored = saver.serde.loads_typed((kind, blob))
        for ranges in (None, [], [[0, 1]], [[2, 2]], [[True, 3]], [[1, 4]]):
            changed = saver.serde.dumps_typed(dict(stored, message_ranges=ranges))
            await saver.conn.execute(
                "UPDATE checkpoints SET type=?,checkpoint=? WHERE checkpoint_id=?",
                (*changed, stored["id"]),
            )
            await saver.conn.commit()
            with pytest.raises(UnreadableChat):
                await anext(chat_store.message_pages(saver, config(), limit=1))
        await saver.conn.execute(
            "UPDATE checkpoints SET type=?,checkpoint=? WHERE checkpoint_id=?",
            (*saver.serde.dumps_typed(dict(stored, id="wrong")), stored["id"]),
        )
        await saver.conn.commit()
        with pytest.raises(UnreadableChat):
            await anext(chat_store.message_pages(saver, config(), limit=1))
        stored.pop("message_ranges")
        stored.pop("message_file")
        stored["channel_values"]["messages"] = [HumanMessage("unindexed")]
        await saver.conn.execute(
            "UPDATE checkpoints SET type=?,checkpoint=? WHERE checkpoint_id=?",
            (*saver.serde.dumps_typed(stored), stored["id"]),
        )
        await saver.conn.commit()
        with pytest.raises(UnreadableChat):
            await anext(chat_store.message_pages(saver, config(), limit=1))


async def test_old_page_cannot_cross_a_deleted_threads_reused_id(tmp_path):
    async with open_chat_store(tmp_path) as saver:
        await put(saver, [HumanMessage("old"), HumanMessage("last")])
        pages = chat_store.message_pages(saver, config(), limit=1)
        assert (await anext(pages)).messages == [HumanMessage("last")]
        await saver.adelete_thread("t")
        await put(saver, [HumanMessage("replacement")])
        with pytest.raises(UnreadableChat):
            await anext(pages)
        assert await messages(saver) == [HumanMessage("replacement")]


@pytest.mark.parametrize("damage", ["body", "index", "size"])
async def test_damaged_older_line_fails_its_whole_page(tmp_path, damage):
    async with open_chat_store(tmp_path) as saver:
        last = HumanMessage("last")
        await put(saver, [HumanMessage("first"), AIMessage("reply"), last])
        if damage == "body":
            path = next((tmp_path / "chats").glob("*.jsonl"))
            path.write_bytes(path.read_bytes().replace(b"first", b"fault"))
        else:
            await saver.conn.execute(
                "DELETE FROM lines WHERE n=1"
                if damage == "index"
                else "UPDATE lines SET size=-1 WHERE n=1"
            )
            await saver.conn.commit()
        pages = chat_store.message_pages(saver, config(), limit=1)
        assert (await anext(pages)).messages == [last]
        with pytest.raises(UnreadableChat):
            await anext(pages)
        with pytest.raises(UnreadableChat):
            await messages(saver)


async def test_round_trip_edits_and_rewinds(tmp_path):
    photo = HumanMessage(
        [{"type": "image_url", "image_url": {"url": "data:image/png;base64,AA=="}}],
        id="1",
        response_metadata={"nested": [1]},
    )
    answer = AIMessage("你好\na", id="2")
    result = ToolMessage("result", tool_call_id="c", id="3", artifact=b"\x00\x80")
    text = HumanMessage("lone \ud800", id="4")
    async with open_chat_store(tmp_path) as s:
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
    async with open_chat_store(tmp_path) as s:
        assert await messages(s) == [answer]
        history = [r async for r in s.alist(config(), filter={"step": 3})]
        assert len(history) == 7
        assert history[3].parent_config == second
        assert history[3].checkpoint["channel_values"]["messages"] == [photo, answer, result, text]


@pytest.mark.parametrize("provided", [False, True])
async def test_equal_text_keeps_distinct_ids_across_repair_and_rewind(tmp_path, provided):
    def ids(items):
        return [m.id for m in items]

    a, b = [HumanMessage("same", id=k) if provided else HumanMessage("same") for k in ("a", "b")]
    assert a.id != b.id
    original = [
        HumanMessage("start"),
        AIMessage("", tool_calls=[{"name": "lookup", "args": {}, "id": "call"}]),
        a,
        b,
    ]
    async with open_chat_store(tmp_path) as s:
        first = await put(s, original)
        repaired, changed = answer_every_tool_call(await messages(s, first))
        assert changed and isinstance(repaired[2], ToolMessage)
        fixed = await put(s, repaired, first)
        assert ids(await messages(s, fixed)) == ids(repaired)
        short = await put(s, [b], fixed)
        await put(s, [a, b], short)
        assert ids(await messages(s)) == [a.id, b.id]

    async with open_chat_store(tmp_path) as s:
        assert ids(await messages(s)) == [a.id, b.id]
        assert ids(await messages(s, first)) == ids(original)
        pages = [p async for p in chat_store.message_pages(s, fixed, limit=10)]
        assert len(pages) == 1 and ids(pages[0].messages) == ids(repaired)


async def test_json_round_trip_requires_the_original_message_id(tmp_path):
    message = HumanMessage("same")
    async with open_chat_store(tmp_path) as s:
        with patch.object(chat_store, "messages_from_dict", return_value=[HumanMessage("same")]):
            await put(s, [message])
            assert (await messages(s))[0].id == message.id


@pytest.mark.parametrize("damage", ["file", "header", "body", "index", "short", "name"])
async def test_never_reads_a_prefix(tmp_path, damage):
    async with open_chat_store(tmp_path) as s:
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
        with pytest.raises(UnreadableChat):
            await anext(chat_store.message_pages(s, config(), limit=2))


async def test_unindexed_file_and_pending_delete(tmp_path, caplog):
    cfg = config("../CON:TeSt")
    async with open_chat_store(tmp_path) as s:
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
    async with open_chat_store(tmp_path) as s:
        assert not stale.exists()
        assert orphan.read_bytes() == b"unpublished" and orphan.name in caplog.text
        assert await messages(s, cfg) == [HumanMessage("two")]
        assert await messages(s, config("../con:test")) == [HumanMessage("three")]


async def test_reserves_apply_before_append(tmp_path, monkeypatch):
    async with open_chat_store(tmp_path) as s:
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
    async with open_chat_store(tmp_path) as s:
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


def _crash(tmp_path, stage):
    async def run():
        async with open_chat_store(tmp_path) as s:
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
    a, b, c = map(HumanMessage, ["a", "b", "c"])
    async with open_chat_store(tmp_path) as s:
        await put(s, [a])
    finished(child(_crash, tmp_path, stage), 33)
    expected = [a, b] if stage == "after" else [a]
    async with open_chat_store(tmp_path) as s:
        assert await messages(s) == expected
        await put(s, [*expected, c])
        assert await messages(s) == [*expected, c]
        if stage == "middle":
            raw = next((tmp_path / "chats").glob("*.jsonl")).read_bytes().splitlines()
            assert len(raw[2]) == 10 and json.loads(raw[3])["n"] == 2


def _writer(tmp_path, prefix, barrier):
    async def run():
        async with open_chat_store(tmp_path) as s:
            barrier.wait(30)
            for i in range(6):
                for thread in ("scheduled-shared", prefix + "~run"):
                    await put(s, [HumanMessage(f"{prefix}{i}")], config(thread, "child"))

    asyncio.run(run())


async def test_two_processes(tmp_path):
    async with open_chat_store(tmp_path):
        pass
    barrier = multiprocessing.get_context("spawn").Barrier(2)
    jobs = [child(_writer, tmp_path, k, barrier) for k in "AB"]
    for proc in jobs:
        finished(proc)
    async with open_chat_store(tmp_path) as s:
        for thread, prefixes in (("scheduled-shared", "AB"), ("A~run", "A"), ("B~run", "B")):
            texts = [
                r.checkpoint["channel_values"]["messages"][0].content
                async for r in s.alist(config(thread, "child"))
            ]
            assert sorted(texts) == [f"{p}{i}" for p in prefixes for i in range(6)]


def _slow_checkpoint(tmp_path, held, release, committed):
    async def run():
        async with open_chat_store(tmp_path) as s:
            sync = os.fsync

            def slow_sync(fd):
                held.set()
                assert release.wait(30)
                sync(fd)

            with patch.object(os, "fsync", slow_sync):
                await put(s, [HumanMessage("other")], config("other", "child"))
        committed.set()

    asyncio.run(run())


@pytest.mark.parametrize("mode", ["recover", "still_locked", "cancel"])
async def test_checkpoint_busy_before_append(tmp_path, mode):
    ctx = multiprocessing.get_context("spawn")
    held, release, committed = ctx.Event(), ctx.Event(), ctx.Event()
    started, proceed = threading.Event(), threading.Event()
    a, b = map(HumanMessage, ["before", "after"])
    async with open_chat_store(tmp_path) as s:
        await put(s, [a])
        path = next((tmp_path / "chats").glob("*.jsonl"))
        before = path.read_bytes()
        proc = child(_slow_checkpoint, tmp_path, held, release, committed)
        try:
            assert held.wait(30)
            original_write = s._write
            connect = sqlite3.connect
            attempts = 0

            def observe(*args):
                nonlocal attempts
                attempts += 1
                started.set()
                if mode == "cancel":
                    assert proceed.wait(30)
                try:
                    return original_write(*args)
                finally:
                    if attempts == 1 and mode == "recover":
                        # Release the other real writer only once the first
                        # acquisition has failed, before the retry can begin.
                        assert path.read_bytes() == before
                        release.set()
                        assert committed.wait(30)

            # Shorten only this synthetic connection's busy wait, so testing
            # the exhausted wait does not cost five seconds in every CI run.
            with (
                patch.object(sqlite3, "connect", lambda p: connect(p, timeout=0.05)),
                patch.object(s, "_write", side_effect=observe),
                patch.object(s.log, "store", wraps=s.log.store) as store,
            ):
                if mode == "recover":
                    await put(s, [a, b])
                    assert attempts == 2 and store.call_count == 1
                elif mode == "still_locked":
                    with pytest.raises(sqlite3.OperationalError) as err:
                        await put(s, [a, b])
                    assert err.value.sqlite_errorcode == sqlite3.SQLITE_BUSY
                    assert attempts == 2 and store.call_count == 0
                else:
                    task = asyncio.create_task(put(s, [a, b]))
                    assert await asyncio.to_thread(started.wait, 30)
                    task.cancel()
                    proceed.set()
                    with pytest.raises(asyncio.CancelledError):
                        await task
                    assert attempts == 1 and store.call_count == 0
            if mode != "recover":
                assert path.read_bytes() == before
            assert await messages(s) == ([a, b] if mode == "recover" else [a])
        finally:
            proceed.set()
            release.set()
            finished(proc)
        assert await messages(s, config("other", "child")) == [HumanMessage("other")]
        # A failed/cancelled acquisition leaves the saver usable. The physical
        # log and the committed references agree after the next successful save.
        if mode != "recover":
            await put(s, [a, b])
        assert await messages(s) == [a, b]
        records = [json.loads(line) for line in path.read_bytes().splitlines()]
        assert [r["n"] for r in records if "n" in r] == [1, 2]
        assert len([r async for r in s.alist(config())]) == 2


async def test_cancel_checkpoint_during_busy_backoff(tmp_path):
    a, b = map(HumanMessage, ["before", "after"])
    async with open_chat_store(tmp_path) as s:
        await put(s, [a])
        path = next((tmp_path / "chats").glob("*.jsonl"))
        before = path.read_bytes()
        waiting = asyncio.Event()

        async def pause(_delay):
            waiting.set()
            await asyncio.Future()

        connect = sqlite3.connect
        with closing(connect(s.database)) as holder:
            holder.execute("BEGIN IMMEDIATE")
            with (
                patch.object(sqlite3, "connect", lambda p: connect(p, timeout=0.05)),
                patch.object(s, "_write", wraps=s._write) as attempts,
                patch.object(s.log, "store", wraps=s.log.store) as store,
                patch.object(chat_store.asyncio, "sleep", side_effect=pause),
            ):
                save = asyncio.create_task(put(s, [a, b]))
                entered = asyncio.create_task(waiting.wait())
                try:
                    done, _ = await asyncio.wait(
                        {save, entered}, timeout=30, return_when=asyncio.FIRST_COMPLETED
                    )
                    if save in done:
                        await save  # A failed first acquisition is not a completed retry.
                    assert entered in done
                    save.cancel()
                    with pytest.raises(asyncio.CancelledError):
                        await save
                    assert attempts.call_count == 1 and store.call_count == 0
                finally:
                    entered.cancel()
                    save.cancel()
                    await asyncio.gather(entered, save, return_exceptions=True)
            holder.rollback()
        assert path.read_bytes() == before and await messages(s) == [a]
        await put(s, [a, b])
        assert await messages(s) == [a, b]


async def test_checkpoint_busy_after_append_is_not_retried(tmp_path):
    a, b = map(HumanMessage, ["before", "after"])
    async with open_chat_store(tmp_path) as s:
        await put(s, [a])
        original_store = s.log.store

        def fail_after_append(*args):
            original_store(*args)
            error = sqlite3.OperationalError("database is locked")
            error.sqlite_errorcode = sqlite3.SQLITE_BUSY
            raise error

        with (
            patch.object(s.log, "store", side_effect=fail_after_append) as store,
            pytest.raises(sqlite3.OperationalError) as err,
        ):
            await put(s, [a, b])
        assert err.value.sqlite_errorcode == sqlite3.SQLITE_BUSY
        assert store.call_count == 1
        assert await messages(s) == [a]
        assert len([r async for r in s.alist(config())]) == 1
        await put(s, [a, b])
        assert await messages(s) == [a, b]
        assert len([r async for r in s.alist(config())]) == 2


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
    ctx = multiprocessing.get_context("spawn")
    ready, done = ctx.Event(), ctx.Event()
    async with open_chat_store(tmp_path) as s:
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
    async with open_chat_store(tmp_path):
        assert not path.exists()


async def test_compaction_metadata_keeps_tuples_on_disk(tmp_path):
    summary = HumanMessage(
        "summary",
        additional_kwargs={"lc_source": "summarization"},
        response_metadata={
            "coscribe_summary_inputs": [("workspace", "big.txt", None), None],
            "nested": [(1, (2, 3))],
        },
    )
    async with open_chat_store(tmp_path) as saver:
        await put(saver, [summary])
    async with open_chat_store(tmp_path) as saver:
        assert await messages(saver) == [summary]
        assert "packed" in lines(tmp_path)[1]


async def test_alternating_threads_reuse_bounded_independent_snapshots(tmp_path):
    async with open_chat_store(tmp_path) as saver:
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
    async with open_chat_store(tmp_path) as saver:
        await put(saver, [HumanMessage("x" * (8 * 1024**2))])
        assert not saver.log.cache
        assert len((await messages(saver))[0].content) == 8 * 1024**2


async def test_list_conversations_skips_only_the_unreadable_transcript(tmp_path):
    from coscribe.tools import build_conversation_tools

    async with open_chat_store(tmp_path) as saver:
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


async def test_parallel_result_survives_restart_and_approval(tmp_path):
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
    async with open_chat_store(tmp_path) as saver:
        graph = agent(saver)
        await graph.ainvoke({"messages": [HumanMessage("start")]}, cfg)
        waiting = await graph.aget_state(cfg)
        assert waiting.interrupts[0].value == {"approve": "write"}
        assert calls == ["sent"]
    async with open_chat_store(tmp_path) as saver:
        graph = agent(saver)
        page = await anext(chat_store.message_pages(saver, cfg, limit=1))
        assert page.pending_writes and page.messages == await messages(saver, cfg)
        source = CheckpointConversations(saver, lambda _: WorkspaceScope(tmp_path))
        with pytest.raises(CheckpointConversations.FullHistoryRequired):
            await anext(source.stored_pages("scheduled-job", limit=1))
        restored = await graph.aget_state(cfg)
        assert restored.next == waiting.next
        assert restored.interrupts == waiting.interrupts
        assert restored.values == waiting.values
        result = await graph.ainvoke(Command(resume="yes"), cfg)
        assert sorted(m.content for m in result["messages"]) == ["done", "start", "yes"]
        assert calls == ["sent"]


async def test_nan_in_artifact_and_metadata_survives_reopen(tmp_path):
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
    async with open_chat_store(tmp_path) as saver:
        await put(saver, chat)
    async with open_chat_store(tmp_path) as saver:
        restored = await messages(saver)
        assert restored[:-1] == chat[:-1]
        assert restored[-1].id == "result"
        assert math.isnan(restored[-1].artifact["v"])
        assert math.isnan(restored[-1].response_metadata["nested"][0])


@pytest.mark.parametrize("link", ["file", "folder"])
async def test_a_linked_store_is_refused(tmp_path, link):
    state, elsewhere = tmp_path / "state", tmp_path / "elsewhere"
    async with open_chat_store(elsewhere) as saver:
        await put(saver, [HumanMessage("theirs")])
    state.mkdir()
    folder = state / "chats"
    index = elsewhere / "chats" / "runtime_lg_checkpoints.sqlite"
    try:
        if link == "folder":
            folder.symlink_to(elsewhere / "chats", target_is_directory=True)
        else:
            folder.mkdir()
            (folder / index.name).symlink_to(index)
    except OSError:
        pytest.skip("links unavailable")
    with pytest.raises(ValueError, match="Linked chat"):
        async with open_chat_store(state):
            pytest.fail("the store must stay inside the state directory")


async def test_a_database_beside_the_store_is_left_alone(tmp_path):
    beside = tmp_path / "runtime_lg_checkpoints.sqlite"
    async with AsyncSqliteSaver.from_conn_string(str(beside)) as other:
        await put(other, [HumanMessage("earlier")])
    before = beside.read_bytes()
    async with open_chat_store(tmp_path) as saver:
        assert [r async for r in saver.alist(None)] == []
        await put(saver, [HumanMessage("new")])
    assert beside.read_bytes() == before

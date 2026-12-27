"""The page previews nothing shows any more go, and every one something still shows stays."""

import asyncio
import json
import os
import sqlite3
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

import pytest

pytest.importorskip("langgraph", reason="needs the langgraph_spike extra installed")

from langchain_core.messages import AIMessage, HumanMessage, RemoveMessage, ToolMessage
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.graph.message import REMOVE_ALL_MESSAGES
from langgraph.types import interrupt

from coscribe.conversation import PreviewCleanup, preview_cleanup
from coscribe.runtime import ToolMetadata
from coscribe.runtime_lg import CheckpointConversations
from coscribe.tools import ScheduledRun, ScheduledTriggerStore, SubAgentTask, SubAgentTaskStore
from coscribe.tools.bookkeeping import subagent_tasks
from coscribe.tools.bookkeeping.scheduled_tasks import create_trigger

DAY = 24 * 60 * 60


def picture(state: Path, *, age: float = 2 * DAY) -> str:
    path = state / "previews" / f"{uuid4().hex}.png"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"pixels")
    then = time.time() - age
    os.utime(path, (then, then))
    return path.name


def left(state: Path) -> set[str]:
    return {p.name for p in (state / "previews").iterdir()}


def config(thread: str) -> dict[str, Any]:
    return {"configurable": {"thread_id": thread}}


@pytest.fixture(autouse=True)
def _no_pause(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(preview_cleanup, "_PAUSE", 0)
    monkeypatch.setattr(preview_cleanup, "_SETTLE", 0)


@pytest.fixture
async def saver(tmp_path: Path) -> AsyncIterator[Any]:
    async with CheckpointConversations.open(tmp_path) as opened:
        yield opened


def chat(saver: Any, *, ask: bool = False) -> Any:
    """A graph whose tool returns the picture its turn names, as a write tool's result does."""

    def call(state: MessagesState) -> dict[str, Any]:
        n = len(state["messages"])
        calls = [{"name": "WriteDocument", "args": {}, "id": f"c{n}"}]
        return {"messages": [AIMessage(content="", tool_calls=calls)]}

    def tool(state: MessagesState) -> dict[str, Any]:
        if ask:
            interrupt({"approve": state["messages"][-2].content})
        result = json.dumps({"path": "a.docx", "preview_path": state["messages"][-2].content})
        call_id = state["messages"][-1].tool_calls[0]["id"]
        return {"messages": [ToolMessage(content=result, tool_call_id=call_id)]}

    graph = StateGraph(MessagesState)
    graph.add_node("call", call)
    graph.add_node("tool", tool)
    graph.add_edge(START, "call")
    graph.add_edge("call", "tool")
    graph.add_edge("tool", END)
    return graph.compile(checkpointer=saver)


async def turn(agent: Any, thread: str, name: str) -> None:
    await agent.ainvoke({"messages": [HumanMessage(content=name)]}, config(thread))


def chat_session() -> Any:
    return SimpleNamespace(_approvals=SimpleNamespace(open_prompts={}), _turn_lock=asyncio.Lock())


def cleanup(state: Path, saver: Any, sessions: dict[str, Any] | None = None) -> PreviewCleanup:
    return PreviewCleanup(state, lambda: saver, sessions or {})


async def test_a_chat_keeps_its_pictures_and_an_unused_one_goes(tmp_path: Path, saver: Any) -> None:
    shown, unused = picture(tmp_path), picture(tmp_path)
    await turn(chat(saver), "chat", shown)

    removed = await cleanup(tmp_path, saver).run()

    assert left(tmp_path) == {shown}
    assert (removed.files, removed.size, removed.kept_all_because) == (1, 6, None)
    assert unused not in left(tmp_path)


async def test_what_paging_back_still_shows_is_kept(tmp_path: Path, saver: Any) -> None:
    before, after = picture(tmp_path), picture(tmp_path)
    picture(tmp_path)
    agent = chat(saver)
    await turn(agent, "chat", before)
    summary = HumanMessage(content="Context compacted", id="summary")
    await agent.aupdate_state(
        config("chat"), {"messages": [RemoveMessage(id=REMOVE_ALL_MESSAGES), summary]}
    )
    await turn(agent, "chat", after)
    await CheckpointConversations.prune(saver, "chat")
    current = (await agent.aget_state(config("chat"))).values["messages"]
    assert before not in str(current)

    await cleanup(tmp_path, saver).run()

    assert left(tmp_path) == {before, after}


async def test_a_deleted_chats_pictures_go_at_the_next_run(tmp_path: Path, saver: Any) -> None:
    gone, kept = picture(tmp_path), picture(tmp_path)
    agent = chat(saver)
    await turn(agent, "gone", gone)
    await turn(agent, "kept", kept)
    # What the log of the app's decisions says about it holds nothing back.
    (tmp_path / "audit.jsonl").write_text(json.dumps({"args": {"preview_name": gone}}) + "\n")
    clean = cleanup(tmp_path, saver)
    assert (await clean.run()).files == 0

    await saver.adelete_thread("gone")
    await clean.run()

    assert left(tmp_path) == {kept}


@pytest.mark.parametrize(
    "thread", ["scheduled-t1-r1", "scheduled-t1-r1~step~2", "chat~step~1", "odd ' id"]
)
async def test_every_kind_of_stored_conversation_counts(
    tmp_path: Path, saver: Any, thread: str
) -> None:
    shown = picture(tmp_path)
    picture(tmp_path)
    await turn(chat(saver), thread, shown)

    await cleanup(tmp_path, saver).run()

    assert left(tmp_path) == {shown}


async def test_a_paused_call_keeps_what_its_pending_write_names(tmp_path: Path, saver: Any) -> None:
    asked = picture(tmp_path)
    picture(tmp_path)
    agent = chat(saver, ask=True)
    await agent.ainvoke({"messages": [HumanMessage(content="hi")]}, config("chat"))
    paused = await saver.aget_tuple(config("chat"))
    await saver.aput_writes(paused.config, [("messages", {"seen": asked})], "another-task")

    await cleanup(tmp_path, saver).run()

    assert left(tmp_path) == {asked}


async def test_an_open_approval_card_keeps_its_before_and_after(tmp_path: Path, saver: Any) -> None:
    before, after = picture(tmp_path), picture(tmp_path)
    picture(tmp_path)
    card = {"type": "approval_required", "before_preview": before, "after_preview": after}
    session = chat_session()
    session._approvals.open_prompts["1"] = card

    await cleanup(tmp_path, saver, {"chat": session}).run()

    assert left(tmp_path) == {before, after}


async def test_a_subagents_report_and_its_own_steps_count(
    tmp_path: Path, saver: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    reported, step = picture(tmp_path), picture(tmp_path)
    picture(tmp_path)
    task = SubAgentTask(
        task_id="sub1",
        thread_id="chat",
        instructions="",
        prompt="",
        tool_names="",
        description="Check the deck",
        status="completed",
        started_at="2026-12-20T10:00:00",
        result=f"See {reported}",
    )
    SubAgentTaskStore(tmp_path).save(task)
    entries = [{"kind": "tool", "result": {"preview_path": step}}]
    monkeypatch.setitem(subagent_tasks._TRANSCRIPTS, "sub1", lambda: entries)

    await cleanup(tmp_path, saver).run()

    assert left(tmp_path) == {reported, step}


async def test_scheduled_and_workflow_runs_count(tmp_path: Path, saver: Any) -> None:
    in_steps, in_answers = picture(tmp_path), picture(tmp_path)
    picture(tmp_path)
    store = ScheduledTriggerStore(tmp_path)
    trigger = create_trigger(store, name="t", kind="manual", at="", prompt="p")
    steps = [{"id": "write", "output": {"preview_path": in_steps}}]
    trigger.runs.append(
        ScheduledRun("r1", "scheduled-t-r1", "2026-12-20T10:00:00", "manual", steps=steps)
    )
    store.save(trigger)
    answers = tmp_path / "workflow_agents" / "key.json"
    answers.parent.mkdir()
    answers.write_text(json.dumps({"call": {"args": {"preview_name": in_answers}}}))

    await cleanup(tmp_path, saver).run()

    assert left(tmp_path) == {in_steps, in_answers}


async def test_a_recorded_reply_a_resumed_turn_may_get_counts(tmp_path: Path, saver: Any) -> None:
    replied = picture(tmp_path)
    picture(tmp_path)
    metadata = ToolMetadata(risk_category="WRITE_LOCAL")
    effect = metadata.claim_effect(tmp_path, "chat", "c1", "WriteDocument", {})
    effect.complete(json.dumps({"preview_path": replied}))
    metadata.claim_effect(tmp_path, "chat", "c2", "WriteDocument", {})

    await cleanup(tmp_path, saver).run()

    assert left(tmp_path) == {replied}


async def test_young_pictures_and_files_that_are_not_previews_stay(
    tmp_path: Path, saver: Any
) -> None:
    young = picture(tmp_path, age=DAY - 600)
    old = picture(tmp_path)
    others = [f"{'a' * 31}.png", f"{'A' * 32}.png", f"{'a' * 32}.jpg", "logo.png"]
    for name in others:
        path = tmp_path / "previews" / name
        path.write_bytes(b"x")
        os.utime(path, (0, 0))
    (tmp_path / "previews" / f"{'b' * 32}.png").mkdir()

    await cleanup(tmp_path, saver).run()

    assert left(tmp_path) == {young, *others, f"{'b' * 32}.png"}
    assert old not in left(tmp_path)


async def _damaged_chat(tmp_path: Path, saver: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    await turn(chat(saver), "chat", "hello")
    await saver.conn.execute("UPDATE checkpoints SET checkpoint = X'C1'")
    await saver.conn.commit()


async def _damaged_record(tmp_path: Path, saver: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "subagent_tasks").mkdir()
    (tmp_path / "subagent_tasks" / "a.json").write_text('{"task_id": "a", "resu')


async def _unreadable_record(tmp_path: Path, saver: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    read = preview_cleanup.read_bytes_with_retry

    def refuse(path: Path) -> bytes:
        if path.name == "notes.md":
            raise PermissionError("in use")
        return read(path)

    (tmp_path / "scheduled_tasks").mkdir()
    (tmp_path / "scheduled_tasks" / "notes.md").write_text("x")
    monkeypatch.setattr(preview_cleanup, "read_bytes_with_retry", refuse)


async def _linked_folder(tmp_path: Path, saver: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "previews" / "elsewhere").mkdir()
    try:
        (tmp_path / "subagent_tasks").symlink_to(tmp_path / "previews" / "elsewhere")
    except OSError:
        pytest.skip("this account may not make links")


async def _damaged_replies(tmp_path: Path, saver: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "effects.sqlite").write_bytes(b"not a database, but long enough to be read as one")


@pytest.mark.parametrize(
    "spoil",
    [_damaged_chat, _damaged_record, _unreadable_record, _linked_folder, _damaged_replies],
)
async def test_anything_that_cannot_be_read_keeps_every_picture(
    tmp_path: Path,
    saver: Any,
    monkeypatch: pytest.MonkeyPatch,
    spoil: Callable[[Path, Any, pytest.MonkeyPatch], Awaitable[None]],
) -> None:
    unused = picture(tmp_path)
    await spoil(tmp_path, saver, monkeypatch)

    removed = await cleanup(tmp_path, saver).run()

    assert unused in left(tmp_path)
    assert removed.files == 0 and removed.kept_all_because


async def test_a_picture_made_during_the_look_stays(
    tmp_path: Path, saver: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    picture(tmp_path)
    clean = cleanup(tmp_path, saver)
    look = clean._named
    made: list[str] = []

    async def named(saver: Any) -> set[str]:
        made.append(picture(tmp_path, age=0))
        return await look(saver)

    monkeypatch.setattr(clean, "_named", named)
    await clean.run()

    assert len(made) == 1 and left(tmp_path) == set(made)


async def test_a_picture_carried_from_chat_to_chat_during_the_look_stays(
    tmp_path: Path, saver: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Each time the store is listed the picture's chat is still there, and each time the chats
    are then read it has moved on to a copy."""
    shown = picture(tmp_path)
    picture(tmp_path)
    agent = chat(saver)
    await turn(agent, "a-first", "hello")
    await turn(agent, "copy-0", shown)
    real, moves = saver.alist, 0

    def alist(*args: Any, **kwargs: Any) -> Any:
        async def pages() -> AsyncIterator[Any]:
            nonlocal moves
            await turn(agent, f"copy-{moves + 1}", shown)
            await saver.adelete_thread(f"copy-{moves}")
            moves += 1
            async for page in real(*args, **kwargs):
                yield page

        return pages()

    monkeypatch.setattr(saver, "alist", alist)
    clean = cleanup(tmp_path, saver)

    for _ in range(3):
        done = await clean.run()
        assert done.files == 0 and done.changed
    assert moves > 2 and shown in left(tmp_path)

    monkeypatch.setattr(saver, "alist", real)
    assert (await clean.run()).files == 1
    assert left(tmp_path) == {shown}


async def test_a_record_that_moves_while_the_files_are_read_keeps_its_picture(
    tmp_path: Path, saver: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    shown = picture(tmp_path)
    picture(tmp_path)
    record = tmp_path / "wakes" / "a.json"
    record.parent.mkdir()
    record.write_text(json.dumps({"picture": shown}))
    clean = cleanup(tmp_path, saver)
    real = clean._in_files

    def in_files() -> set[str]:
        # Away while the files are read, and back under another name afterwards.
        data = record.read_text()
        record.unlink()
        named = real()
        record.with_name("b.json").write_text(data)
        return named

    monkeypatch.setattr(clean, "_in_files", in_files)
    done = await clean.run()
    assert done.files == 0 and done.changed

    monkeypatch.setattr(clean, "_in_files", real)
    assert (await clean.run()).files == 1
    assert left(tmp_path) == {shown}


async def test_nothing_goes_while_a_chat_is_being_copied(tmp_path: Path, saver: Any) -> None:
    picture(tmp_path)
    clean = cleanup(tmp_path, saver)
    with preview_cleanup.copies.one():
        done = await clean.run()
        assert done.files == 0 and done.changed
    assert (await clean.run()).files == 1


async def test_nothing_goes_while_a_turn_may_be_about_to_save(tmp_path: Path, saver: Any) -> None:
    unused = picture(tmp_path)
    working = chat_session()
    clean = cleanup(tmp_path, saver, {"chat": working})
    async with working._turn_lock:
        done = await clean.run()
        assert done.files == 0 and done.changed and left(tmp_path) == {unused}
        # Waiting for the person, it has saved what it knows.
        working._approvals.open_prompts["1"] = {"type": "approval_required"}
        assert (await clean.run()).files == 1


@pytest.mark.parametrize("step", ["_named", "_move_away"])
@pytest.mark.parametrize("where", ["chat", "record", "another connection", "card"])
async def test_a_picture_named_between_the_look_and_the_removal_stays(
    tmp_path: Path, saver: Any, monkeypatch: pytest.MonkeyPatch, step: str, where: str
) -> None:
    """A person can type the name of an old picture at any time."""
    asked, unused = picture(tmp_path), picture(tmp_path)
    agent = chat(saver)
    await turn(agent, "chat", "hello")
    session = chat_session()
    clean = cleanup(tmp_path, saver, {"chat": session})
    loop = asyncio.get_running_loop()

    async def name_it() -> None:
        if where == "chat":
            await turn(agent, "chat", asked)
        elif where == "record":
            (tmp_path / "a.json").write_text(json.dumps({"picture": asked}))
        elif where == "card":
            session._approvals.open_prompts["1"] = {"before_preview": asked}
        else:
            async with CheckpointConversations.open(tmp_path) as other:
                await turn(chat(other), "chat", asked)

    real = getattr(clean, step)

    async def named(*args: Any) -> set[str]:
        found: set[str] = await real(*args)
        await name_it()
        return found

    def move_away(names: set[str]) -> None:
        real(names)
        assert left(tmp_path) == {"removing"}
        asyncio.run_coroutine_threadsafe(name_it(), loop).result()

    monkeypatch.setattr(clean, step, named if step == "_named" else move_away)
    done = await clean.run()

    assert done.files == 0 and done.changed
    assert left(tmp_path) == {asked, unused}

    monkeypatch.setattr(clean, step, real)
    assert (await clean.run()).files == 1
    assert left(tmp_path) == {asked}


@pytest.mark.parametrize("other", [False, True], ids=["this app", "another connection"])
async def test_no_chat_is_saved_between_the_last_check_and_the_removal(
    tmp_path: Path, saver: Any, monkeypatch: pytest.MonkeyPatch, other: bool
) -> None:
    unused = picture(tmp_path)
    clean = cleanup(tmp_path, saver)
    loop, remove = asyncio.get_running_loop(), clean._remove
    saves: list[Any] = []

    async with CheckpointConversations.open(tmp_path) as second:
        agent = chat(second if other else saver)

        def removing(names: set[str]) -> preview_cleanup.Removed:
            saves.append(asyncio.run_coroutine_threadsafe(turn(agent, "chat", unused), loop))
            time.sleep(0.2)
            with closing(sqlite3.connect(saver.path)) as db:
                assert db.execute("SELECT count(*) FROM checkpoints").fetchone() == (0,)
            return remove(names)

        monkeypatch.setattr(clean, "_remove", removing)
        assert (await clean.run()).files == 1
        await asyncio.wrap_future(saves[0])
        assert (await chat(saver).aget_state(config("chat"))).values["messages"]


async def test_two_clean_ups_at_once_keep_what_either_found_a_name_of(
    tmp_path: Path, saver: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The first one moved the picture away on an old look; the second one knows its name."""
    asked = picture(tmp_path)
    first, second = cleanup(tmp_path, saver), cleanup(tmp_path, saver)
    agent, loop, move = chat(saver), asyncio.get_running_loop(), first._move_away

    async def meanwhile() -> None:
        await turn(agent, "chat", asked)
        real = second._versions
        looks = 0

        async def versions(store: Any) -> Any:
            nonlocal looks
            looks += 1
            if looks == 2:
                move({asked})
            return await real(store)

        monkeypatch.setattr(second, "_versions", versions)
        picture(tmp_path)
        assert (await second.run()).files == 1

    def move_away(names: set[str]) -> None:
        asyncio.run_coroutine_threadsafe(meanwhile(), loop).result()
        move(names)

    monkeypatch.setattr(first, "_move_away", move_away)
    assert (await first.run()).changed
    assert left(tmp_path) == {asked}


async def test_a_message_another_app_had_on_its_way_keeps_its_picture(
    tmp_path: Path, saver: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(preview_cleanup, "_SETTLE", 0.5)
    asked, unused = picture(tmp_path), picture(tmp_path)
    clean = cleanup(tmp_path, saver)
    async with (
        CheckpointConversations.open(tmp_path) as second,
        second.lock,
    ):
        # It began while the picture was in its folder, and is stored after the move.
        sent = asyncio.create_task(turn(chat(second), "chat", asked))
        await asyncio.sleep(0)
        running = asyncio.create_task(clean.run())
        while asked in left(tmp_path):
            await asyncio.sleep(0.01)
        second.lock.release()
        await sent
        done = await running
        await second.lock.acquire()

    assert done.files == 0 and done.changed
    assert left(tmp_path) == {asked, unused}


async def test_nothing_goes_while_another_program_is_saving(tmp_path: Path, saver: Any) -> None:
    unused = picture(tmp_path)
    await saver.conn.execute("PRAGMA busy_timeout = 10")
    with closing(sqlite3.connect(saver.path)) as db:
        db.execute("BEGIN IMMEDIATE")
        done = await cleanup(tmp_path, saver).run()
        assert done.files == 0 and done.changed and left(tmp_path) == {unused}
        db.rollback()
    assert (await cleanup(tmp_path, saver).run()).files == 1


async def test_pictures_a_stopped_app_left_half_way_come_back(tmp_path: Path, saver: Any) -> None:
    name = picture(tmp_path)
    away = tmp_path / "previews" / "removing"
    away.mkdir()
    (tmp_path / "previews" / name).rename(away / name)

    app = asyncio.create_task(cleanup(tmp_path, saver).repeat())
    await asyncio.sleep(0.2)
    app.cancel()

    assert left(tmp_path) == {name}


async def test_a_run_that_something_changed_under_is_repeated_soon(
    tmp_path: Path, saver: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(preview_cleanup, "START_DELAY", 0)
    monkeypatch.setattr(preview_cleanup, "HOUR", 0.01)
    clean = cleanup(tmp_path, saver)
    runs = 0

    async def run() -> preview_cleanup.Removed:
        nonlocal runs
        runs += 1
        return preview_cleanup.Removed(kept_all_because="moved", changed=runs < 3)

    monkeypatch.setattr(clean, "run", run)
    app = asyncio.create_task(clean.repeat())
    await asyncio.sleep(0.5)
    app.cancel()

    assert runs == 3


async def test_a_turn_can_save_while_the_chats_are_read(
    tmp_path: Path, saver: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    unused = picture(tmp_path)
    agent = chat(saver)
    for n in range(4):
        await turn(agent, "chat", f"turn {n}")
    monkeypatch.setattr(preview_cleanup, "_PAUSE", 0.01)
    clean = cleanup(tmp_path, saver)
    running = asyncio.create_task(clean.run())
    await asyncio.sleep(0.03)

    await turn(agent, "other", "meanwhile")

    assert not running.done()
    assert (await running).changed and left(tmp_path) == {unused}
    assert (await clean.run()).files == 1


async def test_it_runs_once_a_day_however_often_the_app_starts(
    tmp_path: Path, saver: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(preview_cleanup, "START_DELAY", 0)
    monkeypatch.setattr(preview_cleanup, "HOUR", 0.01)

    async def started(name: str, *, goes: bool) -> None:
        app = asyncio.create_task(cleanup(tmp_path, saver).repeat())
        for _ in range(500 if goes else 20):
            await asyncio.sleep(0.01)
            if goes and name not in left(tmp_path):
                break
        # Long enough for the time of the run to be written.
        await asyncio.sleep(0.1)
        app.cancel()
        assert (name not in left(tmp_path)) is goes

    await started(picture(tmp_path), goes=True)
    second = picture(tmp_path)
    await started(second, goes=False)
    for at in (time.time() - DAY - 1, time.time() + DAY):
        (tmp_path / "preview-cleanup.json").write_text(json.dumps({"at": at}))
        await started(second, goes=True)
        second = picture(tmp_path)


async def test_a_picture_another_program_holds_is_left_for_the_next_run(
    tmp_path: Path, saver: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    held, free = picture(tmp_path), picture(tmp_path)
    unlink = Path.unlink

    def refuse(self: Path, missing_ok: bool = False) -> None:
        if self.name == held:
            raise PermissionError("in use")
        unlink(self, missing_ok)

    monkeypatch.setattr(Path, "unlink", refuse)

    assert (await cleanup(tmp_path, saver).run()).files == 1
    assert left(tmp_path) == {held} and free not in left(tmp_path)


async def test_a_preview_record_moves_and_returns_with_its_picture(
    tmp_path: Path, saver: Any
) -> None:
    name = picture(tmp_path)
    record = tmp_path / "previews" / (name + ".json")
    record.write_bytes(b"metadata")
    service = cleanup(tmp_path, saver)
    service._move_away([name])
    assert not record.exists() and name not in left(tmp_path)
    service._put_back()
    assert left(tmp_path) == {name, record.name}
    removed = await service.run()
    assert (removed.files, removed.size) == (1, 14)
    assert not left(tmp_path)


async def test_an_interrupted_record_move_keeps_the_pair_for_another_run(
    tmp_path: Path, saver: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    name = picture(tmp_path)
    record = tmp_path / "previews" / (name + ".json")
    record.write_bytes(b"metadata")
    rename = Path.rename

    def move(path: Path, target: Path) -> Path:
        if path == record:
            raise PermissionError("in use")
        return rename(path, target)

    service = cleanup(tmp_path, saver)
    with monkeypatch.context() as blocked:
        blocked.setattr(Path, "rename", move)
        assert (await service.run()).files == 0
        assert left(tmp_path) == {name, record.name}
    assert (await service.run()).files == 1
    assert not left(tmp_path)


@pytest.mark.parametrize("replaced", [False, True])
async def test_a_blocked_record_is_retried_only_while_it_is_the_same_unused_orphan(
    tmp_path: Path, saver: Any, monkeypatch: pytest.MonkeyPatch, replaced: bool
) -> None:
    name = picture(tmp_path)
    folder = tmp_path / "previews"
    record = folder / (name + ".json")
    record.write_bytes(b"metadata")
    unrelated = folder / f"{uuid4().hex}.png.json"
    unrelated.touch()
    os.utime(unrelated, (0, 0))
    held = []
    unlink = Path.unlink

    def refuse(path: Path, missing_ok: bool = False) -> None:
        if name in path.name and path.suffix == ".json":
            assert not (folder / name).exists() and not (folder / "removing" / name).exists()
            held.append(path)
            raise PermissionError("in use")
        unlink(path, missing_ok=missing_ok)

    with monkeypatch.context() as blocked:
        blocked.setattr(Path, "unlink", refuse)
        removed = await cleanup(tmp_path, saver).run()
        assert (removed.files, removed.size) == (1, 6)
    [pending] = held
    assert pending.is_file() and not (folder / name).exists()
    session = chat_session()
    session._approvals.open_prompts["pending"] = {"before_preview": name}
    assert (await cleanup(tmp_path, saver, {"chat": session}).run()).size == 0
    assert pending.is_file()
    live = folder / name
    live.touch()
    assert (await cleanup(tmp_path, saver).run()).size == 0
    assert live.is_file() and pending.is_file()
    live.rename(tmp_path / "retained.png")
    if replaced:
        pending.write_bytes(b"replacement")
    recovered = await cleanup(tmp_path, saver).run()
    assert pending.exists() == replaced
    assert (recovered.files, recovered.size) == (0, 0 if replaced else 8)
    assert unrelated.is_file()
    if not replaced:
        assert left(tmp_path) == {unrelated.name}


async def test_a_blocked_picture_keeps_its_record_for_the_next_cleanup(
    tmp_path: Path, saver: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    name = picture(tmp_path)
    record = tmp_path / "previews" / (name + ".json")
    record.touch()
    unlink = Path.unlink

    def refuse(path: Path, missing_ok: bool = False) -> None:
        if path.name == name:
            raise PermissionError("in use")
        unlink(path, missing_ok=missing_ok)

    with monkeypatch.context() as blocked:
        blocked.setattr(Path, "unlink", refuse)
        assert (await cleanup(tmp_path, saver).run()).files == 0
    assert left(tmp_path) == {name, record.name}
    assert (await cleanup(tmp_path, saver).run()).files == 1
    assert not left(tmp_path)

# ruff: noqa: E402
"""Tests for runtime_lg/selfwake.py's poll_due_wakes -- the resume half of
Phase 4's suspend/resume primitives (tools/bookkeeping/selfwake.py holds the create/
list/cancel half, covered by tests/test_selfwake_tool.py instead).

Builds a real ChatSessionLG against a real (temporary) chat store
checkpointer and a scripted fake chat model, same pattern
tests/test_web.py's FakeToolCallingChatModel/_client_lg use -- this file
skips the FastAPI/WebSocket layer entirely and drives ChatSessionLG plus
poll_due_wakes directly, since what's under test is the poll-and-resume
logic itself, not the web transport around it.
"""

import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("langgraph", reason="needs the langgraph_spike extra installed")

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult

from coscribe.config import Settings
from coscribe.conversation import ChatSessionLG
from coscribe.conversation import session as conversation_session
from coscribe.runtime_lg import CheckpointConversations
from coscribe.runtime_lg.selfwake import poll_due_wakes
from coscribe.tools.bookkeeping import background_tasks
from coscribe.tools.bookkeeping.background_tasks import BackgroundTask, BackgroundTaskStore
from coscribe.tools.bookkeeping.selfwake import WakeRequest, WakeStore
from coscribe.tools.bookkeeping.subagent_tasks import SubAgentTask, SubAgentTaskStore


class FakeToolCallingChatModel(BaseChatModel):
    """Same shape as test_web.py's identical class -- cycles through
    `responses` in order, streaming each as a single AIMessageChunk."""

    responses: list[AIMessage]
    i: int = 0

    def bind_tools(self, tools: Any, *, tool_choice: str | None = None, **kwargs: Any) -> Any:
        return self

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        message = self.responses[self.i]
        self.i += 1
        return ChatResult(generations=[ChatGeneration(message=message)])

    def _stream(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> Any:
        message = self.responses[self.i]
        self.i += 1
        chunk = AIMessageChunk(content=message.content or "", tool_calls=message.tool_calls)
        yield ChatGenerationChunk(message=chunk)

    @property
    def _llm_type(self) -> str:
        return "fake-tool-calling-chat-model"


class _FakeContextWindowClient:
    def get_context_window(self, model: str) -> int:
        return 128_000


def _settings(tmp_path: Path) -> Settings:
    return Settings(
        _env_file=None,  # type: ignore[call-arg]
        default_model="fake:model",
        workspace_root=tmp_path / "workspace",
        state_dir=tmp_path / "state",
        skills_dir=tmp_path / "skills",
        memory_path=tmp_path / "MEMORY.md",
        # A naming call would take one of the scripted replies these tests count.
        auto_title_threads=False,
        prompt_suggestions=False,
        folder_briefs=False,
        save_offers=False,
    )  # type: ignore[arg-type]


async def _make_get_session(
    settings: Settings, checkpointer: Any, fake_model: FakeToolCallingChatModel, monkeypatch: Any
) -> Any:
    monkeypatch.setattr(
        conversation_session,
        "resolve_chat_model",
        lambda *a, **k: fake_model,
    )

    async def get_session(thread_id: str) -> ChatSessionLG:
        return ChatSessionLG(
            thread_id=thread_id,
            settings=settings,
            context_window_client=_FakeContextWindowClient(),  # type: ignore[arg-type]
            custom_providers={},
            extra_tools=[],
            checkpointer=checkpointer,
        )

    return get_session


async def test_past_due_timer_wake_resumes_its_thread(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pruned: list[str] = []
    prune = CheckpointConversations.prune

    async def observe(saver: Any, thread_id: str) -> int:
        count = await prune(saver, thread_id)
        pruned.append(thread_id)
        return count

    monkeypatch.setattr(CheckpointConversations, "prune", staticmethod(observe))
    settings = _settings(tmp_path)
    fake_model = FakeToolCallingChatModel(responses=[AIMessage(content="good morning!")])
    async with CheckpointConversations.open(tmp_path) as checkpointer:
        get_session = await _make_get_session(settings, checkpointer, fake_model, monkeypatch)
        wake_store = WakeStore(settings.state_dir)
        wake_store.save(
            WakeRequest(
                wake_id="wake-1",
                thread_id="thread-1",
                kind="timer",
                reason="say good morning",
                created_at=datetime.now(UTC).isoformat(),
                status="pending",
                wake_at=(datetime.now(UTC) - timedelta(minutes=5)).isoformat(),
            )
        )

        fired = await poll_due_wakes(settings.state_dir, get_session)

    assert [w.wake_id for w in fired] == ["wake-1"]
    assert fake_model.i == 1  # a real turn ran
    resolved = wake_store.load("wake-1")
    assert resolved is not None
    assert resolved.status == "woken"
    assert resolved.woken_at is not None
    assert pruned == ["thread-1"]


async def test_two_wakes_share_a_pending_prune_until_the_store_closes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    settings = _settings(tmp_path)
    model = FakeToolCallingChatModel(responses=[AIMessage("one"), AIMessage("two")])
    store = WakeStore(settings.state_dir)
    now = datetime.now(UTC)
    for wake_id in ("first", "second"):
        store.save(
            WakeRequest(
                wake_id=wake_id,
                thread_id="shared",
                kind="timer",
                reason="check again",
                created_at=now.isoformat(),
                status="pending",
                wake_at=(now - timedelta(minutes=1)).isoformat(),
            )
        )

    release = asyncio.Event()
    finished: list[str] = []
    prune = CheckpointConversations.prune

    async def hold(saver: Any, thread_id: str) -> int:
        await release.wait()
        count = await prune(saver, thread_id)
        finished.append(thread_id)
        return count

    monkeypatch.setattr(CheckpointConversations, "prune", staticmethod(hold))
    async with CheckpointConversations.open(settings.state_dir) as checkpointer:
        create = await _make_get_session(settings, checkpointer, model, monkeypatch)
        session = await create("shared")

        async def get_session(thread_id: str) -> ChatSessionLG:
            assert thread_id == session.thread_id
            return session

        try:
            fired = await poll_due_wakes(settings.state_dir, get_session)
        finally:
            release.set()

    assert {wake.wake_id for wake in fired} == {"first", "second"}
    assert model.i == 2
    assert finished == ["shared"]
    assert not [r for r in caplog.records if r.name == "asyncio" and r.levelname == "ERROR"]


async def test_future_timer_wake_stays_pending(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = _settings(tmp_path)
    fake_model = FakeToolCallingChatModel(responses=[AIMessage(content="too early")])
    async with CheckpointConversations.open(tmp_path) as checkpointer:
        get_session = await _make_get_session(settings, checkpointer, fake_model, monkeypatch)
        wake_store = WakeStore(settings.state_dir)
        wake_store.save(
            WakeRequest(
                wake_id="wake-2",
                thread_id="thread-1",
                kind="timer",
                reason="not yet",
                created_at=datetime.now(UTC).isoformat(),
                status="pending",
                wake_at=(datetime.now(UTC) + timedelta(hours=1)).isoformat(),
            )
        )

        fired = await poll_due_wakes(settings.state_dir, get_session)

    assert fired == []
    assert fake_model.i == 0  # no turn ran
    resolved = wake_store.load("wake-2")
    assert resolved is not None
    assert resolved.status == "pending"


async def test_wake_hitting_a_gated_tool_call_resolves_promptly_not_hangs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Regression test for a real bug found via live testing: a wake-
    triggered turn that hits an approval-gated tool call (Write is
    WRITE_LOCAL, requires approval) used to hang the calling coroutine
    forever -- _resolve_pending_approvals would create a real
    asyncio.Future and await it, resolved only by a genuine incoming WS
    message that SilentSocket (nobody is watching) can never send. For a
    poll-loop caller like poll_due_wakes, that wedges the *entire*
    background poller on the very first unattended wake that happens to
    touch a gated tool, not just this one thread. Fixed by
    _can_resolve_approvals's check in web/session.py, skipping
    _resolve_pending_approvals entirely for a silent socket and leaving
    the interrupt durably paused in the checkpointer instead (same state
    resume_after_reconnect already knows how to pick up later). Wrapped in
    asyncio.wait_for so a regression fails loudly with a TimeoutError
    instead of hanging the test suite itself."""
    from langchain_core.messages import ToolCall

    settings = _settings(tmp_path)
    call = ToolCall(name="Write", args={"path": "note.txt", "content": "hi"}, id="call_1")
    fake_model = FakeToolCallingChatModel(responses=[AIMessage(content="", tool_calls=[call])])
    async with CheckpointConversations.open(tmp_path) as checkpointer:
        get_session = await _make_get_session(settings, checkpointer, fake_model, monkeypatch)
        wake_store = WakeStore(settings.state_dir)
        wake_store.save(
            WakeRequest(
                wake_id="wake-5",
                thread_id="thread-1",
                kind="timer",
                reason="write a note",
                created_at=datetime.now(UTC).isoformat(),
                status="pending",
                wake_at=(datetime.now(UTC) - timedelta(minutes=5)).isoformat(),
            )
        )

        fired = await asyncio.wait_for(poll_due_wakes(settings.state_dir, get_session), timeout=30)

    assert [w.wake_id for w in fired] == ["wake-5"]
    # The gated Write call was never approved -- the file must not exist.
    assert not (tmp_path / "workspace" / "note.txt").exists()


async def test_unattended_wake_in_auto_mode_keeps_the_persons_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from langchain_core.messages import ToolCall

    settings = _settings(tmp_path)
    # Auto mode asks the person before it deletes a file the conversation didn't make (0073), and
    # nobody is present at an unattended wake, so the delete is refused without the reviewer.
    (tmp_path / "workspace").mkdir(exist_ok=True)
    (tmp_path / "workspace" / "note.txt").write_text("hi", encoding="utf-8")
    call = ToolCall(name="DeleteFile", args={"path": "note.txt"}, id="call_1")
    fake_model = FakeToolCallingChatModel(
        responses=[AIMessage(content="", tool_calls=[call]), AIMessage(content="done")]
    )
    async with CheckpointConversations.open(tmp_path) as checkpointer:
        make_session = await _make_get_session(settings, checkpointer, fake_model, monkeypatch)

        async def get_session(thread_id: str) -> ChatSessionLG:
            session = await make_session(thread_id)
            session.auto_mode = True
            return session

        WakeStore(settings.state_dir).save(
            WakeRequest(
                wake_id="wake-auto",
                thread_id="thread-1",
                kind="timer",
                reason="delete the note",
                created_at=datetime.now(UTC).isoformat(),
                status="pending",
                wake_at=(datetime.now(UTC) - timedelta(minutes=5)).isoformat(),
            )
        )

        fired = await asyncio.wait_for(poll_due_wakes(settings.state_dir, get_session), timeout=30)

    assert [w.wake_id for w in fired] == ["wake-auto"]
    assert (tmp_path / "workspace" / "note.txt").exists()
    assert fake_model.i == 2


async def test_task_wake_fires_once_the_background_task_is_no_longer_running(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = _settings(tmp_path)
    fake_model = FakeToolCallingChatModel(responses=[AIMessage(content="it finished")])
    task_store = BackgroundTaskStore(settings.state_dir)
    task_store.save(
        BackgroundTask(
            task_id="task-1",
            thread_id="thread-1",
            language="python",
            description="crunch some numbers",
            status="succeeded",
            started_at=datetime.now(UTC).isoformat(),
            finished_at=datetime.now(UTC).isoformat(),
            exit_code=0,
        )
    )
    async with CheckpointConversations.open(tmp_path) as checkpointer:
        get_session = await _make_get_session(settings, checkpointer, fake_model, monkeypatch)
        wake_store = WakeStore(settings.state_dir)
        wake_store.save(
            WakeRequest(
                wake_id="wake-6",
                thread_id="thread-1",
                kind="task",
                reason="tell me when it's done",
                created_at=datetime.now(UTC).isoformat(),
                status="pending",
                task_id="task-1",
            )
        )

        fired = await poll_due_wakes(settings.state_dir, get_session)

    assert [w.wake_id for w in fired] == ["wake-6"]
    assert fake_model.i == 1


async def test_task_wake_stays_pending_while_the_task_is_still_running(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = _settings(tmp_path)
    fake_model = FakeToolCallingChatModel(responses=[AIMessage(content="still going")])
    task_store = BackgroundTaskStore(settings.state_dir)
    running = BackgroundTask(
        task_id="task-2",
        thread_id="thread-1",
        language="python",
        description="a long job",
        status="running",
        started_at=datetime.now(UTC).isoformat(),
    )
    task_store.save(running)
    # A task this process holds no handle for counts as interrupted, not running.
    monkeypatch.setitem(background_tasks._LIVE, "task-2", (running, object()))
    async with CheckpointConversations.open(tmp_path) as checkpointer:
        get_session = await _make_get_session(settings, checkpointer, fake_model, monkeypatch)
        wake_store = WakeStore(settings.state_dir)
        wake_store.save(
            WakeRequest(
                wake_id="wake-7",
                thread_id="thread-1",
                kind="task",
                reason="tell me when it's done",
                created_at=datetime.now(UTC).isoformat(),
                status="pending",
                task_id="task-2",
            )
        )

        fired = await poll_due_wakes(settings.state_dir, get_session)

    assert fired == []
    assert fake_model.i == 0


def _finished_subagent(state_dir: Path, task_id: str) -> None:
    SubAgentTaskStore(state_dir).save(
        SubAgentTask(
            task_id=task_id,
            thread_id="thread-1",
            instructions="",
            prompt="p",
            tool_names="",
            description="research",
            status="succeeded",
            started_at=datetime.now(UTC).isoformat(),
            result="all done",
            background=True,
        )
    )


async def test_a_chain_of_sub_agent_reports_winds_down_then_waits_for_the_user(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = _settings(tmp_path)
    fake_model = FakeToolCallingChatModel(
        responses=[AIMessage(content=f"noted {i}") for i in range(3)]
    )
    async with CheckpointConversations.open(tmp_path) as checkpointer:
        session = await (await _make_get_session(settings, checkpointer, fake_model, monkeypatch))(
            "thread-1"
        )
        for i in range(3):
            _finished_subagent(settings.state_dir, f"t{i}")
        session._report_turns_in_row = 2

        await session._report_subagent("t0", [])
        await session._report_subagent("t1", [])
        session._report_turns_in_row = 5
        await session._report_subagent("t2", [])

        state = await session.lg_agent.aget_state(session.config)
    humans = [str(m.content) for m in state.values["messages"] if m.type == "human"]
    assert len(humans) == 2
    assert "Tell the user where things stand" in humans[0]
    assert SubAgentTaskStore(settings.state_dir).load("t2").reported is False


async def test_wake_cancelled_during_session_setup_skips_delivery(tmp_path: Path) -> None:
    from unittest.mock import AsyncMock

    wakes = WakeStore(tmp_path)
    wakes.save(
        WakeRequest("wake", "thread", "timer", "remind me", "2025-01-01", wake_at="2025-01-01")
    )
    session = AsyncMock()

    async def get_session(thread_id: str) -> Any:
        wakes.cancel_for_thread(thread_id)
        return session

    assert await poll_due_wakes(tmp_path, get_session) == []
    session.handle_user_message.assert_not_awaited()


class _Tab:
    def __init__(self) -> None:
        self.cards: asyncio.Queue[dict[str, Any]] = asyncio.Queue()

    async def send_json(self, data: dict[str, Any]) -> None:
        if data["type"] == "approval_required":
            self.cards.put_nowait(data)

    async def card(self) -> dict[str, Any]:
        return await asyncio.wait_for(self.cards.get(), timeout=15)


def _timer(wakes: WakeStore, name: str, thread: str = "chat") -> WakeRequest:
    wake = WakeRequest(name, thread, "timer", name, "2025-01-01", wake_at="2025-01-02")
    wakes.save(wake)
    return wake


async def _drain_chat(chat: ChatSessionLG) -> None:
    # Lock release schedules inbox and checkpoint work. Let both finish before closing SQLite.
    await asyncio.gather(*chat._report_tasks)
    if task := chat._checkpoint_upkeep._task:
        await task


def _asking_model() -> FakeToolCallingChatModel:
    from langchain_core.messages import ToolCall

    write = ToolCall(
        name="Write", args={"path": "note.txt", "content": "synthetic note"}, id="note"
    )
    return FakeToolCallingChatModel(
        responses=[
            AIMessage(content="", tool_calls=[write]),
            AIMessage(content="answered"),
            AIMessage(content="reminded"),
        ]
    )


async def test_a_visible_card_does_not_block_another_threads_wake(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = _settings(tmp_path)
    model = _asking_model()
    wakes = WakeStore(settings.state_dir)
    async with CheckpointConversations.open(settings.state_dir) as saver:
        make = await _make_get_session(settings, saver, model, monkeypatch)
        chat = await make("chat")
        tab = _Tab()
        turn = asyncio.create_task(chat.handle_user_message("write", tab))
        try:
            card = await tab.card()
            first = _timer(wakes, "a")
            other = _timer(wakes, "b", "another")

            async def get_session(thread: str) -> ChatSessionLG:
                return chat if thread == "chat" else await make(thread)

            fired = await asyncio.wait_for(poll_due_wakes(settings.state_dir, get_session), 5)
            assert [w.wake_id for w in fired] == [other.wake_id]
            assert wakes.load("a") == first and not turn.done() and model.i == 2
            wakes.cancel_for_thread("chat")
            chat.resolve_approval(card["id"], False)
            await asyncio.wait_for(turn, timeout=10)
            assert await poll_due_wakes(settings.state_dir, get_session) == []
            cancelled = wakes.load("a")
            assert cancelled is not None and cancelled.status == "cancelled" and model.i == 3
        finally:
            turn.cancel()
            await asyncio.gather(turn, return_exceptions=True)
            await _drain_chat(chat)


@pytest.mark.parametrize("approve", [True, False])
async def test_due_wake_waits_for_the_same_approval_across_restart(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, approve: bool
) -> None:
    from coscribe.runtime_lg import AuditLog, chat_turn

    settings = _settings(tmp_path)
    state = settings.state_dir
    model = _asking_model()
    wakes = WakeStore(state)
    audit = AuditLog(state)
    note = settings.workspace_root / "note.txt"
    async with CheckpointConversations.open(state) as saver:
        make = await _make_get_session(settings, saver, model, monkeypatch)
        chat = await make("chat")
        tab = _Tab()
        turn = asyncio.create_task(chat.handle_user_message("write", tab))
        try:
            first = await tab.card()
            original = await chat_turn.chat_pauses(chat.lg_agent, chat.config)
            assert original and original[0].requests[0]["args"] == first["arguments"]
        finally:
            chat.abandon_orphaned_turn(tab)
            await asyncio.gather(turn, return_exceptions=True)
            await _drain_chat(chat)

    due = _timer(wakes, "due")
    async with CheckpointConversations.open(state) as saver:
        make = await _make_get_session(settings, saver, model, monkeypatch)
        chat = await make("chat")

        async def session(thread: str) -> ChatSessionLG:
            assert thread == "chat"
            return chat

        assert await poll_due_wakes(state, session) == []
        assert wakes.load("due") == due and model.i == 1
        assert await chat_turn.chat_pauses(chat.lg_agent, chat.config) == original
        assert audit.read_all() == [] and not note.exists()
        live = _Tab()
        resume = asyncio.create_task(chat.resume_after_reconnect(live))
        try:
            card = await live.card()
            assert card["id"] != first["id"] and card["tool_name"] == "Write"
            assert card["arguments"] == first["arguments"]
            assert await asyncio.wait_for(poll_due_wakes(state, session), 2) == []
            assert wakes.load("due") == due and model.i == 1
            chat.resolve_approval(card["id"], approve)
            await asyncio.wait_for(resume, 10)
        finally:
            resume.cancel()
            await asyncio.gather(resume, return_exceptions=True)
        assert model.i == 2
        assert [w.wake_id for w in await poll_due_wakes(state, session)] == ["due"]
        assert await poll_due_wakes(state, session) == [] and model.i == 3
        finished = wakes.load("due")
        assert finished is not None and finished.status == "woken"
        messages = (await chat.lg_agent.aget_state(chat.config)).values["messages"]
        (receipt,) = [m for m in messages if m.type == "tool"]
        assert receipt.tool_call_id == "note"
        if approve:
            assert note.read_bytes() == b"synthetic note" and receipt.status == "success"
        else:
            assert not note.exists() and "User rejected" in str(receipt.content)
        (decision,) = audit.read_all()
        assert decision.reason == "human" and decision.arguments == first["arguments"]
        assert decision.decision == ("approve" if approve else "reject")
        await _drain_chat(chat)


async def test_cancel_during_the_checkpoint_read_prevents_delivery(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coscribe.runtime_lg import chat_turn

    settings = _settings(tmp_path)
    state = settings.state_dir
    model = _asking_model()
    wakes = WakeStore(state)
    _timer(wakes, "due")
    async with CheckpointConversations.open(state) as saver:
        make = await _make_get_session(settings, saver, model, monkeypatch)
        chat = await make("chat")

        async def session(thread: str) -> ChatSessionLG:
            return chat

        paused = chat_turn.chat_pauses

        async def cancel_while_reading(agent: Any, config: Any) -> Any:
            result = await paused(agent, config)
            assert chat._turn_lock.locked()
            wakes.cancel_for_thread("chat")
            return result

        monkeypatch.setattr(chat_turn, "chat_pauses", cancel_while_reading)
        assert await poll_due_wakes(state, session) == []
        cancelled = wakes.load("due")
        assert cancelled is not None and cancelled.status == "cancelled"
        assert model.i == 0 and not chat._turn_lock.locked()
        await _drain_chat(chat)


async def test_an_approval_from_a_wake_parks_only_the_following_wake(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coscribe.runtime_lg import chat_turn

    settings = _settings(tmp_path)
    state = settings.state_dir
    model = _asking_model()
    wakes = WakeStore(state)
    _timer(wakes, "first")
    next_wake = _timer(wakes, "second")
    async with CheckpointConversations.open(state) as saver:
        make = await _make_get_session(settings, saver, model, monkeypatch)
        chat = await make("chat")

        async def session(thread: str) -> ChatSessionLG:
            return chat

        assert [w.wake_id for w in await poll_due_wakes(state, session)] == ["first"]
        assert model.i == 1 and wakes.load("second") == next_wake
        paused = await chat_turn.chat_pauses(chat.lg_agent, chat.config)
        assert paused and paused[0].requests[0]["name"] == "Write"
        assert await poll_due_wakes(state, session) == []
        assert await chat_turn.chat_pauses(chat.lg_agent, chat.config) == paused
        assert wakes.load("second") == next_wake and model.i == 1
        assert not (settings.workspace_root / "note.txt").exists()
        await _drain_chat(chat)


def _observe_activity(chat: ChatSessionLG, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    from types import SimpleNamespace

    events: list[str] = []

    def activity(thread: str, active: bool) -> None:
        events.append("start" if active else "end")

    host = SimpleNamespace(set_active=activity, cancel=lambda thread: events.append("cancel"))
    monkeypatch.setattr(conversation_session, "BROWSER_HOST", host)
    monkeypatch.setattr(chat._checkpoint_upkeep, "after_turn", lambda: events.append("upkeep"))
    monkeypatch.setattr(chat, "schedule_inbox_delivery", lambda: events.append("inbox"))
    return events


@pytest.mark.parametrize("source", ["input", "wake"])
async def test_an_admitted_turn_releases_before_inbox_delivery(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: str
) -> None:
    from coscribe.runtime_lg import SilentSocket

    settings = _settings(tmp_path)
    state = settings.state_dir
    model = FakeToolCallingChatModel(responses=[AIMessage(content="ok")])
    async with CheckpointConversations.open(state) as saver:
        chat = await (await _make_get_session(settings, saver, model, monkeypatch))("chat")
        events = _observe_activity(chat, monkeypatch)

        async def session(thread: str) -> ChatSessionLG:
            return chat

        if source == "wake":
            _timer(WakeStore(state), "due")
            assert [w.wake_id for w in await poll_due_wakes(state, session)] == ["due"]
        else:
            await chat.handle_user_message("hello", SilentSocket())
        assert events == ["start", "end", "upkeep", "inbox"]
        assert model.i == 1 and not chat._turn_lock.locked()


@pytest.mark.parametrize("reason", ["pending", "cancel", "error", "interrupted"])
async def test_a_wake_check_is_not_an_active_turn(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, reason: str
) -> None:
    from unittest.mock import AsyncMock

    from coscribe.conversation import ThreadMetaStore
    from coscribe.conversation.events import QueuedSteer
    from coscribe.runtime_lg import SilentSocket, chat_turn

    settings = _settings(tmp_path)
    state = settings.state_dir
    model = _asking_model()
    wakes = WakeStore(state)
    async with CheckpointConversations.open(state) as saver:
        chat = await (await _make_get_session(settings, saver, model, monkeypatch))("chat")
        events = _observe_activity(chat, monkeypatch)
        if reason == "pending":
            await chat.handle_user_message("write", SilentSocket())
            assert await chat_turn.chat_pauses(chat.lg_agent, chat.config)
            events.clear()
        before = model.i
        meta = ThreadMetaStore(state)
        meta.update("chat", archived=True)
        sidebar = meta.get("chat")
        due = _timer(wakes, "due")
        chat._steers.append(QueuedSteer.capture("note", "pending", None))
        send = AsyncMock()
        monkeypatch.setattr(chat, "_send_unread_steers", send)
        paused = chat_turn.chat_pauses
        tab = AsyncMock()

        async def inspect(agent: Any, config: Any) -> Any:
            result = await paused(agent, config)
            await chat.send_state(tab, with_turn=True)
            if reason == "cancel":
                wakes.cancel_for_thread("chat")
            if reason == "error":
                raise OSError("checkpoint unavailable")
            if reason == "interrupted":
                raise asyncio.CancelledError
            return result

        async def session(thread: str) -> ChatSessionLG:
            return chat

        monkeypatch.setattr(chat_turn, "chat_pauses", inspect)
        if reason == "interrupted":
            with pytest.raises(asyncio.CancelledError):
                await poll_due_wakes(state, session)
        else:
            assert await poll_due_wakes(state, session) == []
        await asyncio.sleep(0)
        assert events == []
        tab.send_json.assert_awaited_once()
        snapshot = tab.send_json.await_args.args[0]
        assert not snapshot["turn_in_flight"] and "turn_started_at" not in snapshot
        assert model.i == before and not chat._turn_lock.locked()
        assert meta.get("chat") == sidebar
        send.assert_not_called()
        if reason == "cancel":
            cancelled = wakes.load("due")
            assert cancelled is not None and cancelled.status == "cancelled"
        else:
            assert wakes.load("due") == due


@pytest.mark.parametrize("arrival", ["steer", "message", "stop_and_wait"])
async def test_input_arriving_during_a_wake_check_is_serialized(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, arrival: str
) -> None:
    from coscribe.runtime_lg import SilentSocket, chat_turn, strip_mode_note

    settings = _settings(tmp_path)
    state = settings.state_dir
    model = FakeToolCallingChatModel(responses=[AIMessage(content="ok")])
    wakes = WakeStore(state)
    _timer(wakes, "due")
    async with CheckpointConversations.open(state) as saver:
        chat = await (await _make_get_session(settings, saver, model, monkeypatch))("chat")
        events = _observe_activity(chat, monkeypatch)
        entered, release = asyncio.Event(), asyncio.Event()
        paused = chat_turn.chat_pauses

        async def inspect(agent: Any, config: Any) -> Any:
            result = await paused(agent, config)
            entered.set()
            await release.wait()
            return result

        async def session(thread: str) -> ChatSessionLG:
            return chat

        monkeypatch.setattr(chat_turn, "chat_pauses", inspect)
        polling = asyncio.create_task(poll_due_wakes(state, session))
        await asyncio.wait_for(entered.wait(), 5)
        wakes.cancel_for_thread("chat")
        waiting: asyncio.Task[Any]
        try:
            if arrival == "steer":
                sent = asyncio.Event()
                send = chat._send_unread_steers

                async def deliver() -> None:
                    await send()
                    sent.set()

                monkeypatch.setattr(chat, "_send_unread_steers", deliver)
                chat.add_steer("note", "hello", None)
                waiting = asyncio.create_task(sent.wait())
            elif arrival == "message":
                waiting = asyncio.create_task(chat.handle_user_message("hello", SilentSocket()))
            else:
                waiting = asyncio.create_task(chat.stop_and_wait())
            await asyncio.sleep(0)
            assert chat._turn_lock.locked() and not waiting.done() and not model.i
        finally:
            release.set()
            assert await polling == []
            await asyncio.wait_for(waiting, 10)
        assert not chat._turn_lock.locked() and not chat._steers
        if arrival == "stop_and_wait":
            assert events == [] and model.i == 0
        else:
            assert events == ["start", "end", "upkeep", "inbox"] and model.i == 1
            messages = (await chat.lg_agent.aget_state(chat.config)).values["messages"]
            assert [strip_mode_note(m.content) for m in messages if m.type == "human"] == ["hello"]


async def test_wake_admission_reports_the_same_start_time_as_an_ordinary_turn(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from types import SimpleNamespace

    from coscribe.conversation import turn_lock

    monkeypatch.setattr(turn_lock, "time", SimpleNamespace(time=lambda: 1234.5))
    activity: list[bool] = []
    lock = turn_lock.TurnLock(activity.append)

    async def ready() -> bool:
        assert lock.locked() and not lock.active and lock.turn_started_at is None
        return True

    assert await lock.acquire() is True
    assert lock.turn_started_at == 1_234_500
    assert not await lock.try_acquire_if(ready)
    assert lock.locked() and lock.active
    lock.release()
    assert await lock.try_acquire_if(ready) is True
    assert lock.turn_started_at == 1_234_500
    lock.release()
    await lock.wait_released(1)
    assert not lock.locked() and lock.turn_started_at is None
    assert activity == [True, False, True, False]

# ruff: noqa: E402
"""Tests for delegated sub-agents: runtime_lg/subagents.py's runner and
spawn tools, and tools/bookkeeping/subagent_tasks.py's store and stop. A fake model
drives a real LangGraph agent; the host's decide() stands in for the
session's approval policy.
"""

import asyncio
import functools
import threading
import time
from contextvars import ContextVar
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("langgraph", reason="needs the langgraph_spike extra installed")

import json

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk, BaseMessage, ToolCall
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult

from coscribe.conversation.turn_record import run_recorder, turns_path
from coscribe.needs_permission import NeedsPermission
from coscribe.runtime import tool_metadata
from coscribe.runtime_lg.selfwake import poll_due_wakes
from coscribe.runtime_lg.subagent_kinds import subagent_role
from coscribe.runtime_lg.subagents import (
    SubAgentHost,
    _child_context,
    build_delegation_tools,
    for_subagents,
    subagent_report,
)
from coscribe.tools import WorkspaceScope
from coscribe.tools.bookkeeping import subagent_tasks
from coscribe.tools.bookkeeping.selfwake import WakeRequest, WakeStore
from coscribe.tools.bookkeeping.subagent_tasks import (
    SubAgentTask,
    SubAgentTaskStore,
    build_subagent_task_tools,
    get_subagent_transcript,
    stop_subagent_task,
)


def test_delegate_shares_folder_revocations_but_not_the_parent_stream(tmp_path: Path):
    extra = tmp_path / "extra"
    folders = [extra]
    scope = WorkspaceScope(tmp_path / "main", extra_writable=folders)
    stream = ContextVar("parent_stream")
    token = stream.set(object())
    try:
        with WorkspaceScope.track_extra_folders(folders):
            child = _child_context("worker")
            assert stream not in child
            assert child.run(scope.resolve, str(extra), write=True) == extra.resolve()
    finally:
        stream.reset(token)

    # A background delegate can outlive the parent's turn.
    folders.clear()
    for write in (False, True):
        with pytest.raises((PermissionError, NeedsPermission)):
            child.run(scope.resolve, str(extra), write=write)


class FakeToolCallingChatModel(BaseChatModel):
    """Same shape as test_selfwake_resume.py's identical class."""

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


async def _wait_for_status(
    store: SubAgentTaskStore, task_id: str, status: str, *, timeout: float = 5.0
) -> SubAgentTask:
    async def _poll() -> SubAgentTask:
        while True:
            task = store.load(task_id)
            if task is not None and task.status == status:
                return task
            await asyncio.sleep(0.01)

    return await asyncio.wait_for(_poll(), timeout=timeout)


def _pretend_running(monkeypatch: pytest.MonkeyPatch, task_id: str) -> None:
    runner = asyncio.get_running_loop().create_future()
    monkeypatch.setitem(subagent_tasks._RUNNING, task_id, runner)


@pytest.mark.parametrize(
    "task_id", ["../outside", "..\\outside", "sub/../../outside", "/abs", "", "a.b"]
)
def test_an_id_that_is_not_one_the_store_could_have_made_names_no_file(
    task_id: str, tmp_path: Path
) -> None:
    store = SubAgentTaskStore(tmp_path / "state")
    outside = tmp_path / "state" / "outside.json"
    outside.parent.mkdir(parents=True)
    # A real running record, which reading would settle by rewriting it.
    SubAgentTaskStore(tmp_path / "other").save(
        SubAgentTask(
            task_id="outside",
            thread_id="t",
            instructions="",
            prompt="p",
            tool_names="",
            description="d",
            status="running",
            started_at=datetime.now(UTC).isoformat(),
        )
    )
    outside.write_text((tmp_path / "other" / "subagent_tasks" / "outside.json").read_text())
    before = outside.read_text()

    assert store.load(task_id) is None
    store.delete(task_id)

    assert outside.read_text() == before
    with pytest.raises(ValueError, match="Not a sub-agent task id"):
        store.save(
            SubAgentTask(
                task_id=task_id,
                thread_id="t",
                instructions="",
                prompt="p",
                tool_names="",
                description="d",
                status="running",
                started_at="now",
            )
        )


async def test_a_run_cut_off_by_a_restart_reads_as_stopped(tmp_path: Path) -> None:
    SubAgentTaskStore(tmp_path).save(
        SubAgentTask(
            task_id="orphan",
            thread_id="thread-1",
            instructions="",
            prompt="p",
            tool_names="",
            description="d",
            status="needs_approval",
            started_at=datetime.now(UTC).isoformat(),
            pending_approval={"id": "gone"},
        )
    )

    [task] = SubAgentTaskStore(tmp_path).list_for_thread("thread-1")

    assert task.status == "stopped"
    assert task.pending_approval is None
    assert task.error == "The app restarted while it was running."


def _host(
    tmp_path: Path,
    model: Any,
    decide: Any = None,
    configured: tuple[str, ...] = ("fake:model",),
) -> SubAgentHost:
    changes: list[str] = []

    async def changed(task: SubAgentTask) -> None:
        changes.append(task.status)

    def resolve_model(requested: str) -> tuple[str, Any]:
        if requested and requested not in configured:
            raise ValueError(f"{requested!r} isn't a configured model")
        return requested or "fake:model", model

    async def never_asked(request: dict[str, Any], task: SubAgentTask) -> Any:
        raise AssertionError("nothing here needs a decision")

    return SubAgentHost(
        thread_id="thread-1",
        state_dir=tmp_path,
        resolve_model=resolve_model,
        configured_models=lambda: list(configured),
        decide=decide or never_asked,
        changed=changed,
    )


def _read_note() -> str:
    """Read the note."""
    return "the note says hi"


def _write_note(text: str) -> str:
    """Write the note."""
    return f"wrote {text}"


def _tools() -> list[Any]:
    return [
        tool_metadata(_read_note, risk_category="READ", category="files"),
        tool_metadata(_write_note, risk_category="WRITE_LOCAL", category="files"),
    ]


def _call(name: str, args: dict[str, Any], call_id: str = "c1") -> ToolCall:
    return ToolCall(name=name, args=args, id=call_id)


def _in_background(tools: list[Any]) -> Any:
    [spawn] = tools
    return functools.partial(spawn, run_in_background=True)


def _spawn_tools(host: SubAgentHost) -> tuple[Any, Any]:
    [spawn] = build_delegation_tools(host, _tools())
    return spawn, _in_background([spawn])


@pytest.mark.parametrize("background", [False, True])
@pytest.mark.parametrize(
    ("kind", "tool_names", "required"),
    [
        ("research", "", "_write_note"),
        ("check", "_write_note", "_write_note"),
        ("", "_read_note", "_write_note"),
        ("", "_read_note", "_read_note"),
    ],
)
async def test_write_delegation_is_refused_before_model_selection(
    tmp_path: Path, background: bool, kind: str, tool_names: str, required: str
) -> None:
    host = _host(tmp_path, None)

    def unexpected_model(_: str) -> tuple[str, Any]:
        pytest.fail("A rejected delegation must not resolve the child model")

    host.resolve_model = unexpected_model
    spawn = _spawn_tools(host)[background]
    with pytest.raises(ValueError, match=rf"requires a local file-writing tool \({required}\)"):
        await spawn(
            description="save the note",
            prompt="write a note to disk",
            kind=kind,
            tool_names=tool_names,
            required_write_tool=required,
        )
    assert SubAgentTaskStore(tmp_path).list_for_thread("thread-1") == []


async def test_a_background_run_reports_its_progress_and_result(tmp_path: Path) -> None:
    model = FakeToolCallingChatModel(
        responses=[
            AIMessage(content="", tool_calls=[_call("_read_note", {})]),
            AIMessage(content="it says hi"),
        ]
    )
    _, spawn_background = _spawn_tools(_host(tmp_path, model))

    started = await spawn_background(description="read the note", prompt="what does it say?")
    store = SubAgentTaskStore(tmp_path)
    task = await _wait_for_status(store, started["task_id"], "succeeded")

    assert task.result == "it says hi"
    assert task.model == "fake:model"
    assert task.tool_uses == 1
    assert task.last_tool == {"tool_name": "_read_note", "arguments": {}}
    assert task.background is True
    kinds = [e["kind"] for e in get_subagent_transcript(task.task_id)["entries"]]
    assert kinds == ["user", "tool", "agent"]


@pytest.mark.parametrize("first_done", ["found", "refused"])
async def test_current_tool_is_only_ever_a_call_without_a_result(
    tmp_path: Path, first_done: str
) -> None:
    """Bug 384: the panel said "Searching the web" until the whole run ended."""
    release = threading.Event()

    def _look(what: str) -> str:
        """Look something up."""
        if what == "slow":
            release.wait(5)
        if what == "refused":
            raise ValueError("the site refused")
        return what

    def call(what: str) -> dict[str, Any]:
        return {"tool_name": "_look", "arguments": {"what": what}}

    model = FakeToolCallingChatModel(
        responses=[
            AIMessage(
                content="",
                tool_calls=[
                    _call("_look", {"what": "slow"}, "c1"),
                    _call("_look", {"what": first_done}, "c2"),
                ],
            ),
            AIMessage(content="done"),
        ]
    )
    host = _host(tmp_path, model)
    seen: list[tuple[str, Any]] = []

    async def changed(task: SubAgentTask) -> None:
        seen.append((task.status, task.current_tool))
        if task.current_tool == call("slow"):
            release.set()

    host.changed = changed
    spawn = _in_background(
        build_delegation_tools(host, [tool_metadata(_look, risk_category="READ", category="files")])
    )

    started = await spawn(description="look", prompt="look twice")
    store = SubAgentTaskStore(tmp_path)
    task = await _wait_for_status(store, started["task_id"], "succeeded")

    first = seen.index(("running", call(first_done)))
    assert seen[first + 1 : first + 3] == [("running", call("slow")), ("running", None)]
    assert seen[-1] == ("succeeded", None)
    assert task.last_tool == call(first_done)
    assert task.tool_uses == 2
    _, check, _ = build_subagent_task_tools("thread-1", tmp_path)
    assert "current_tool" not in check(task.task_id)


async def test_spawn_agent_waits_for_the_report(tmp_path: Path) -> None:
    model = FakeToolCallingChatModel(responses=[AIMessage(content="done: 42")])
    spawn, _ = _spawn_tools(_host(tmp_path, model))

    report = await spawn(description="count", prompt="count things", tool_names="_read_note")

    assert report == "done: 42"
    [task] = SubAgentTaskStore(tmp_path).list_for_thread("thread-1")
    assert task.status == "succeeded"
    assert task.background is False


async def test_a_tool_asked_for_by_its_old_id_is_given(tmp_path: Path) -> None:
    def run_python_script(script: str) -> str:
        """Run."""
        return script

    renamed = tool_metadata(run_python_script, name="RunPython", risk_category="READ")
    model = FakeToolCallingChatModel(responses=[AIMessage(content="ran it")])
    [spawn] = build_delegation_tools(_host(tmp_path, model), [*_tools(), renamed])

    report = await spawn(description="run", prompt="run it", tool_names="run_python_script")

    assert report == "ran it"


async def test_a_gated_call_waits_for_the_hosts_decision(tmp_path: Path) -> None:
    model = FakeToolCallingChatModel(
        responses=[
            AIMessage(content="", tool_calls=[_call("_write_note", {"text": "hi"})]),
            AIMessage(content="couldn't write it"),
        ]
    )
    asked: list[dict[str, Any]] = []

    async def decide(request: dict[str, Any], task: SubAgentTask) -> Any:
        asked.append(request)
        task.status = "needs_approval"
        task.pending_approval = {"id": "r1", "tool_name": request["name"]}
        return {"type": "reject", "message": "not now"}

    spawn, _ = _spawn_tools(_host(tmp_path, model, decide))
    report = await spawn(description="write", prompt="write hi", required_write_tool="_write_note")

    assert [r["name"] for r in asked] == ["_write_note"]
    assert report == "couldn't write it"
    [task] = SubAgentTaskStore(tmp_path).list_for_thread("thread-1")
    assert task.status == "succeeded"
    assert task.pending_approval is None
    entries = get_subagent_transcript(task.task_id)["entries"]
    tool_entry = next(e for e in entries if e["kind"] == "tool")
    assert "not now" in str(tool_entry["result"])


async def test_stopping_a_waited_on_sub_agent_hands_the_parent_a_report(tmp_path: Path) -> None:
    release = asyncio.Event()

    async def decide(request: dict[str, Any], task: SubAgentTask) -> Any:
        await release.wait()
        return {"type": "approve"}

    model = FakeToolCallingChatModel(
        responses=[AIMessage(content="", tool_calls=[_call("_write_note", {"text": "x"})])]
    )
    spawn, _ = _spawn_tools(_host(tmp_path, model, decide))
    parent = asyncio.create_task(spawn(description="write", prompt="write x"))
    store = SubAgentTaskStore(tmp_path)
    while not store.list_for_thread("thread-1"):
        await asyncio.sleep(0.01)
    [task] = store.list_for_thread("thread-1")
    await asyncio.sleep(0.05)

    stop_subagent_task(tmp_path, task.task_id)
    report = await asyncio.wait_for(parent, timeout=5)

    assert report == "(the user stopped this sub-agent before it finished)"
    assert store.load(task.task_id).status == "stopped"


async def test_an_unconfigured_model_is_refused(tmp_path: Path) -> None:
    model = FakeToolCallingChatModel(responses=[])
    spawn, _ = _spawn_tools(_host(tmp_path, model))

    with pytest.raises(ValueError, match="isn't a configured model"):
        await spawn(description="x", prompt="y", model="nope:model")
    assert SubAgentTaskStore(tmp_path).list_for_thread("thread-1") == []


async def test_a_run_waiting_on_approval_does_not_fire_its_wake(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _pretend_running(monkeypatch, "sa-3")
    SubAgentTaskStore(tmp_path).save(
        SubAgentTask(
            task_id="sa-3",
            thread_id="thread-1",
            instructions="",
            prompt="y",
            tool_names="",
            description="asking",
            status="needs_approval",
            started_at=datetime.now(UTC).isoformat(),
        )
    )
    WakeStore(tmp_path).save(
        WakeRequest(
            wake_id="wake-sa-3",
            thread_id="thread-1",
            kind="subagent",
            reason="tell me when it's done",
            created_at=datetime.now(UTC).isoformat(),
            status="pending",
            subagent_task_id="sa-3",
        )
    )

    async def get_session(thread_id: str) -> Any:
        raise AssertionError("should not wake")

    assert await poll_due_wakes(tmp_path, get_session) == []


def test_records_from_before_stop_replaced_pause_still_load() -> None:
    task = SubAgentTask.from_dict(
        {
            "task_id": "old",
            "thread_id": "t",
            "instructions": "",
            "prompt": "p",
            "description": "d",
            "status": "paused",
            "started_at": "2026-09-01T00:00:00+00:00",
        }
    )
    assert task.status == "stopped"
    assert task.model == ""


async def test_subagent_wake_fires_once_the_task_is_no_longer_running(tmp_path: Path) -> None:
    task_store = SubAgentTaskStore(tmp_path)
    task_store.save(
        SubAgentTask(
            task_id="sa-1",
            thread_id="thread-1",
            instructions="x",
            prompt="y",
            tool_names="",
            description="a finished sub-agent",
            status="succeeded",
            started_at=datetime.now(UTC).isoformat(),
            finished_at=datetime.now(UTC).isoformat(),
            result="ok",
        )
    )
    wake_store = WakeStore(tmp_path)
    wake_store.save(
        WakeRequest(
            wake_id="wake-sa-1",
            thread_id="thread-1",
            kind="subagent",
            reason="tell me when it's done",
            created_at=datetime.now(UTC).isoformat(),
            status="pending",
            subagent_task_id="sa-1",
        )
    )

    calls: list[str] = []

    async def get_session(thread_id: str) -> Any:
        calls.append(thread_id)

        class _Session:
            async def handle_user_message(self, text: str, socket: Any) -> None:
                pass

        return _Session()

    fired = await poll_due_wakes(tmp_path, get_session)

    assert [w.wake_id for w in fired] == ["wake-sa-1"]
    assert calls == ["thread-1"]


async def test_subagent_wake_stays_pending_while_still_running(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _pretend_running(monkeypatch, "sa-2")
    task_store = SubAgentTaskStore(tmp_path)
    task_store.save(
        SubAgentTask(
            task_id="sa-2",
            thread_id="thread-1",
            instructions="x",
            prompt="y",
            tool_names="",
            description="still going",
            status="running",
            started_at=datetime.now(UTC).isoformat(),
        )
    )
    wake_store = WakeStore(tmp_path)
    wake_store.save(
        WakeRequest(
            wake_id="wake-sa-2",
            thread_id="thread-1",
            kind="subagent",
            reason="tell me when it's done",
            created_at=datetime.now(UTC).isoformat(),
            status="pending",
            subagent_task_id="sa-2",
        )
    )

    async def get_session(thread_id: str) -> Any:
        raise AssertionError("should not resume a thread for a still-pending wake")

    fired = await poll_due_wakes(tmp_path, get_session)

    assert fired == []
    resolved = wake_store.load("wake-sa-2")
    assert resolved is not None
    assert resolved.status == "pending"


def test_a_sub_agent_gets_none_of_its_parents_conversation_tools(tmp_path: Path) -> None:
    def list_subagent_tasks() -> str:
        """List."""
        return ""

    def task_create(content: str) -> str:
        """Plan."""
        return content

    def sleep_for(seconds: int, reason: str) -> str:
        """Sleep."""
        return reason

    parent_only = [
        tool_metadata(list_subagent_tasks, risk_category="READ", category="subagent_tasks"),
        tool_metadata(task_create, risk_category="READ", category="tasks"),
        tool_metadata(sleep_for, risk_category="WRITE_LOCAL", category="selfwake"),
    ]
    [spawn] = build_delegation_tools(_host(tmp_path, None), [*_tools(), *parent_only])

    for name in ("ListAgents", "TaskCreate", "Wait"):
        with pytest.raises(ValueError, match="Unknown tool"):
            asyncio.run(spawn(description="x", prompt="y", tool_names=name))


class _SilentChatModel(FakeToolCallingChatModel):
    """Never answers, like a provider connection that hangs."""

    async def _agenerate(self, *args: Any, **kwargs: Any) -> ChatResult:
        await asyncio.sleep(60)
        raise AssertionError("unreachable")

    async def _astream(self, *args: Any, **kwargs: Any) -> Any:
        await asyncio.sleep(60)
        yield ChatGenerationChunk(message=AIMessageChunk(content=""))


async def test_a_model_that_sends_nothing_fails_the_run(tmp_path: Path) -> None:
    host = _host(tmp_path, _SilentChatModel(responses=[]))
    host.model_stall_seconds = 0.2
    spawn_background = _in_background(build_delegation_tools(host, _tools()))

    started = await spawn_background(description="hang", prompt="anything")
    task = await _wait_for_status(SubAgentTaskStore(tmp_path), started["task_id"], "failed")

    assert "sent nothing for" in (task.error or "")


async def test_a_slow_tool_is_not_taken_for_a_hung_model(tmp_path: Path) -> None:
    stall_seconds = 2.0

    def _slow_read() -> str:
        """Read slowly."""
        time.sleep(stall_seconds + 0.5)
        return "slow but fine"

    model = FakeToolCallingChatModel(
        responses=[
            AIMessage(content="", tool_calls=[_call("_slow_read", {})]),
            AIMessage(content="read it"),
        ]
    )
    host = _host(tmp_path, model)
    host.model_stall_seconds = stall_seconds
    spawn_background = _in_background(
        build_delegation_tools(
            host, [tool_metadata(_slow_read, risk_category="READ", category="files")]
        )
    )

    started = await spawn_background(description="slow", prompt="read slowly")
    task = await _wait_for_status(
        SubAgentTaskStore(tmp_path), started["task_id"], "succeeded", timeout=15
    )

    assert task.result == "read it"


def _finished(status: str, **fields: Any) -> SubAgentTask:
    return SubAgentTask(
        task_id="t1",
        thread_id="thread-1",
        instructions="",
        prompt="p",
        tool_names="",
        description="Research Bosch",
        status=status,
        started_at=datetime.now(UTC).isoformat(),
        model="glm:glm-4.6v",
        background=True,
        **fields,
    )


def test_the_report_carries_the_result_or_the_error() -> None:
    done = subagent_report(_finished("succeeded", result="Four sectors."))
    failed = subagent_report(_finished("failed", error="Error code: 429"), ["summarize it"])

    assert done == (
        '[Sub-agent finished] "Research Bosch" (task t1, glm:glm-4.6v) finished. '
        "Its report:\n\nFour sectors."
    )
    assert failed == (
        '[Sub-agent finished] "Research Bosch" (task t1, glm:glm-4.6v) failed: '
        "Error code: 429\n\nYou asked to be woken for it to: summarize it"
    )


def test_checking_a_finished_run_marks_it_seen(tmp_path: Path) -> None:
    store = SubAgentTaskStore(tmp_path)
    store.save(_finished("failed", error="boom"))
    _, check, _ = build_subagent_task_tools("thread-1", tmp_path)

    assert check("t1")["error"] == "boom"
    assert store.load("t1").reported is True


async def test_the_model_can_stop_a_run_of_its_own(tmp_path: Path) -> None:
    release = asyncio.Event()

    async def decide(request: dict[str, Any], task: SubAgentTask) -> Any:
        await release.wait()
        return {"type": "approve"}

    model = FakeToolCallingChatModel(
        responses=[AIMessage(content="", tool_calls=[_call("_write_note", {"text": "x"})])]
    )
    _, spawn_background = _spawn_tools(_host(tmp_path, model, decide))
    started = await spawn_background(description="write", prompt="write x")
    await asyncio.sleep(0.05)
    stop = _task_stop(tmp_path)

    assert await stop(started["task_id"]) == {"task_id": started["task_id"], "status": "stopped"}
    await _wait_for_status(SubAgentTaskStore(tmp_path), started["task_id"], "stopped")


def _task_stop(tmp_path: Path) -> Any:
    return next(
        t for t in build_subagent_task_tools("thread-1", tmp_path) if t.__name__ == "TaskStop"
    )


async def test_task_stop_refuses_an_id_this_conversation_does_not_have(tmp_path: Path) -> None:
    with pytest.raises(KeyError) as refused:
        await _task_stop(tmp_path)("nope")
    assert (
        refused.value.args[0]
        == "No background task or sub-agent with id 'nope' in this conversation"
    )


def test_task_stop_is_kept_from_sub_agents_and_workflow_agents(tmp_path: Path) -> None:
    from coscribe.runtime_lg.workflow_agent import workflow_agent_tools

    stop = _task_stop(tmp_path)
    assert not for_subagents(stop)
    assert stop not in workflow_agent_tools([stop])


async def test_a_slow_tool_run_after_its_approval_is_not_taken_for_a_hung_model(
    tmp_path: Path,
) -> None:
    stall_seconds = 2.0

    def _slow_write(text: str) -> str:
        """Write slowly."""
        time.sleep(stall_seconds + 0.5)
        return f"wrote {text}"

    async def decide(request: dict[str, Any], task: SubAgentTask) -> Any:
        return {"type": "approve"}

    model = FakeToolCallingChatModel(
        responses=[
            AIMessage(content="", tool_calls=[_call("_slow_write", {"text": "x"})]),
            AIMessage(content="written"),
        ]
    )
    host = _host(tmp_path, model, decide)
    host.model_stall_seconds = stall_seconds
    spawn_background = _in_background(
        build_delegation_tools(
            host, [tool_metadata(_slow_write, risk_category="WRITE_LOCAL", category="files")]
        )
    )

    started = await spawn_background(description="slow write", prompt="write x")
    task = await _wait_for_status(
        SubAgentTaskStore(tmp_path), started["task_id"], "succeeded", timeout=15
    )

    assert task.result == "written"


async def test_a_run_that_uses_all_its_steps_still_reports_what_it_found(tmp_path: Path) -> None:
    model = FakeToolCallingChatModel(
        responses=[
            AIMessage(content="", tool_calls=[_call("_read_note", {}, "c1")]),
            AIMessage(content="", tool_calls=[_call("_read_note", {}, "c2")]),
            AIMessage(content="The note says hi; I didn't get to the rest."),
        ]
    )
    host = _host(tmp_path, model)
    host.max_turns = 2
    spawn_background = _in_background(build_delegation_tools(host, _tools()))

    started = await spawn_background(description="read", prompt="read the note twice")
    task = await _wait_for_status(SubAgentTaskStore(tmp_path), started["task_id"], "succeeded")

    assert task.result == "The note says hi; I didn't get to the rest."


class _RecordingChatModel(FakeToolCallingChatModel):
    seen: list[list[BaseMessage]] = []

    def _stream(self, messages: list[BaseMessage], *args: Any, **kwargs: Any) -> Any:
        self.seen.append(list(messages))
        yield from super()._stream(messages, *args, **kwargs)


async def test_every_sub_agent_is_told_its_step_budget(tmp_path: Path) -> None:
    model = _RecordingChatModel(responses=[AIMessage(content="ok")])
    host = _host(tmp_path, model)
    host.max_turns = 7
    spawn_background = _in_background(build_delegation_tools(host, _tools()))

    started = await spawn_background(description="x", prompt="y", instructions="Be terse.")
    await _wait_for_status(SubAgentTaskStore(tmp_path), started["task_id"], "succeeded")

    system = str(model.seen[0][0].content)
    assert system.startswith("Be terse.")
    assert "at most 7 steps" in system


def test_a_run_the_user_stopped_is_reported_as_such() -> None:
    task = _finished("stopped", stopped_by="user")

    assert subagent_report(task) == (
        '[Sub-agent finished] "Research Bosch" (task t1, glm:glm-4.6v) was stopped by the '
        "user before it finished."
    )


async def test_a_research_sub_agent_gets_its_role_and_only_read_tools(tmp_path: Path) -> None:
    model = _RecordingChatModel(responses=[AIMessage(content="found it")])
    model.seen = []
    spawn_background = _in_background(build_delegation_tools(_host(tmp_path, model), _tools()))

    started = await spawn_background(description="x", prompt="y", kind="research")
    await _wait_for_status(SubAgentTaskStore(tmp_path), started["task_id"], "succeeded")

    assert str(model.seen[0][0].content).startswith("You are a researcher")
    assert [tool.__name__ for tool in subagent_role("research", "").tools(_tools())] == [
        "_read_note"
    ]


def test_a_kinds_tools_stay_when_the_call_writes_its_own_role() -> None:
    role = subagent_role("research", "Be terse.")

    assert role.instructions == "Be terse."
    assert [tool.__name__ for tool in role.tools(_tools())] == ["_read_note"]
    assert len(subagent_role("", "").tools(_tools())) == 2


def test_an_unknown_kind_is_refused(tmp_path: Path) -> None:
    [spawn] = build_delegation_tools(_host(tmp_path, None), _tools())

    with pytest.raises(ValueError, match="research, check"):
        asyncio.run(spawn(description="x", prompt="y", kind="writer"))


def _turn_lines(tmp_path: Path) -> list[dict[str, Any]]:
    text = turns_path(tmp_path).read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines()]


async def test_a_sub_agents_run_leaves_a_line_beside_its_parents(tmp_path: Path) -> None:
    model = FakeToolCallingChatModel(
        responses=[
            AIMessage(content="", tool_calls=[_call("_read_note", {})]),
            AIMessage(content="it says hi"),
        ]
    )
    host = _host(tmp_path, model)
    host.record_run = run_recorder(tmp_path, "thread-1")
    spawn, _ = _spawn_tools(host)

    await spawn(description="read the note", prompt="what does it say?")

    [task] = SubAgentTaskStore(tmp_path).list_for_thread("thread-1")
    [line] = _turn_lines(tmp_path)
    assert line["kind"] == "subagent"
    assert line["thread_id"] == "thread-1"
    assert line["task_id"] == task.task_id
    assert line["outcome"] == "completed"
    assert line["model_calls"] == 2
    assert line["tools"] == {"_read_note": {"calls": 1, "errors": 0}}


async def test_a_stalled_sub_agent_leaves_a_line_that_says_it_failed(tmp_path: Path) -> None:
    host = _host(tmp_path, _SilentChatModel(responses=[]))
    host.model_stall_seconds = 0.2
    host.record_run = run_recorder(tmp_path, "thread-1")
    spawn_background = _in_background(build_delegation_tools(host, _tools()))

    started = await spawn_background(description="hang", prompt="anything")
    await _wait_for_status(SubAgentTaskStore(tmp_path), started["task_id"], "failed")

    [line] = _turn_lines(tmp_path)
    assert line["outcome"] == "error"
    assert line["error"] == "ModelStalled"


async def test_a_sub_agents_tools_run_as_that_sub_agent(tmp_path: Path) -> None:
    from coscribe.runtime import current_agent

    seen: list[str] = []

    def _who() -> str:
        """Who is asking."""
        seen.append(current_agent.get())
        return "noted"

    who = tool_metadata(_who, risk_category="READ", category="files")
    model = FakeToolCallingChatModel(
        responses=[AIMessage(content="", tool_calls=[_call("_who", {})]), AIMessage(content="ok")]
    )
    [spawn] = build_delegation_tools(_host(tmp_path, model), [*_tools(), who])

    await spawn(description="ask", prompt="ask", tool_names="_who")

    [task] = SubAgentTaskStore(tmp_path).list_for_thread("thread-1")
    assert seen == [f"subagent-{task.task_id}"]
    assert current_agent.get() == ""


def test_run_in_background_is_refused_when_background_agents_are_off(tmp_path: Path) -> None:
    host = _host(tmp_path, None)
    host.background_allowed = lambda: False
    _, spawn_background = _spawn_tools(host)
    with pytest.raises(ValueError) as refused:
        asyncio.run(spawn_background(description="x", prompt="y"))
    assert str(refused.value) == (
        "Background sub-agents are turned off in Settings > General; call Agent without "
        "run_in_background, which waits for the report, or do the work in this conversation."
    )
    assert SubAgentTaskStore(tmp_path).list_for_thread("thread-1") == []


def test_background_agent_is_now_agent_and_its_schema_says_so(tmp_path: Path) -> None:
    from coscribe.tool_titles import current_tool_name

    [spawn] = build_delegation_tools(_host(tmp_path, None), _tools())
    assert current_tool_name("BackgroundAgent") == "Agent"
    assert current_tool_name("spawn_agent_background") == "Agent"
    assert "run_in_background: true returns at once with a task_id" in (spawn.__doc__ or "")


async def test_delegate_rejects_another_attempt_before_approval_or_report(tmp_path: Path) -> None:
    from coscribe.runtime_lg.delegate_runner import DelegatePlan, DelegateRun
    from coscribe.workflows import AgentCall, AgentOutput, AgentReply

    task = SubAgentTask("abc123", "thread-1", "", "read", "", "report", "running", "now")
    run = DelegateRun(_host(tmp_path, None), SubAgentTaskStore(tmp_path), task)

    async def execute(plan: DelegatePlan) -> AgentReply:
        assert plan.max_steps == 3
        call = AgentCall("call", "Write", {}, "WRITE_LOCAL")
        with pytest.raises(ValueError, match="Wrong delegate attempt"):
            await run.decide(AgentReply("waiting", "older", call=call))
        return AgentReply("done", "older", output=AgentOutput("stale", None), tokens=44)

    await run.drive(DelegatePlan(task.task_id, task.prompt, "", max_steps=3), execute)
    saved = run.store.load(task.task_id)
    assert saved and saved.status == "failed" and saved.error == "Wrong delegate attempt"
    assert saved.result is None and saved.tokens == 0

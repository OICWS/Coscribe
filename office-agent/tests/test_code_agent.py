"""DelegateToCode in a real conversation: the chat hands a task to the code
module, Codex (tests/fake_codex_app_server.py) asks for approvals, and they
go through the conversation's own approval path."""

from __future__ import annotations

import asyncio
import json
import os
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult
from langgraph.checkpoint.memory import InMemorySaver

from coscribe.code_runtime.launch import CodexHost, LaunchSpec
from coscribe.config import Settings
from coscribe.conversation import ChatSessionLG, agent_assembly
from coscribe.conversation import session as conversation_session
from coscribe.runtime import empty_hooks_config
from coscribe.runtime_lg import code_agent as code_agent_module
from coscribe.runtime_lg.code_agent import (
    CODE_APPROVAL_RISKS,
    CODE_COMMAND_TOOL,
    CODE_TASK_TOOL,
)
from coscribe.tools.bookkeeping import subagent_tasks
from coscribe.tools.bookkeeping.subagent_tasks import (
    SubAgentTask,
    SubAgentTaskStore,
    get_subagent_transcript,
    stop_subagent_task,
)
from tests.environment_helpers import in_environment

from .wire_check import check_event

FAKE = Path(__file__).with_name("fake_codex_app_server.py")


class _Model(BaseChatModel):
    responses: list[AIMessage]
    i: int = 0

    def bind_tools(self, tools: Any, *, tool_choice: str | None = None, **kwargs: Any) -> Any:
        return self

    def _generate(
        self, messages: list[BaseMessage], stop: Any = None, run_manager: Any = None, **kwargs: Any
    ) -> ChatResult:
        message = self.responses[self.i]
        self.i += 1
        return ChatResult(generations=[ChatGeneration(message=message)])

    def _stream(
        self, messages: list[BaseMessage], stop: Any = None, run_manager: Any = None, **kwargs: Any
    ) -> Any:
        message = self.responses[self.i]
        self.i += 1
        yield ChatGenerationChunk(
            message=AIMessageChunk(
                content=message.content or "", tool_calls=message.tool_calls, id=message.id
            )
        )

    @property
    def _llm_type(self) -> str:
        return "fake-code-agent-model"


def _replies(task: str, continue_task: str = "") -> list[AIMessage]:
    # A fresh message each time: one object reused keeps one id and
    # replaces itself in the history.
    args = {"description": "Make a file", "task": task}
    if continue_task:
        args["continue_task"] = continue_task
    call = {"name": CODE_TASK_TOOL, "args": args, "id": "call_code"}
    return [AIMessage(content="", tool_calls=[call]), AIMessage(content="done")]


class _Socket:
    def __init__(
        self, answer: Callable[[dict[str, Any]], bool] | None = None, scope: str | None = None
    ) -> None:
        self.sent: list[dict[str, Any]] = []
        self.answer = answer
        self.scope = scope
        self.session: ChatSessionLG | None = None

    async def send_json(self, payload: dict[str, Any]) -> None:
        check_event(payload)
        self.sent.append(payload)
        if payload.get("type") == "approval_required" and self.answer and self.session:
            self.session.resolve_approval(payload["id"], self.answer(payload), self.scope)

    def of(self, kind: str) -> list[dict[str, Any]]:
        return [p for p in self.sent if p.get("type") == kind]


class _Service:
    def __init__(self, host: CodexHost) -> None:
        self.host = host

    def custom_providers(self) -> dict[str, dict[str, str]]:
        return {"fake": {"base_url": "http://127.0.0.1:9/v1", "api_key": "k"}}

    def command_path(self) -> list[Path]:
        return []

    async def prepare(self) -> CodexHost:
        return self.host


@pytest.fixture
async def codex(tmp_path: Path) -> Any:
    def spec() -> LaunchSpec:
        home = tmp_path / "codex-home"
        return LaunchSpec(
            argv=(sys.executable, str(FAKE)),
            env={
                **os.environ,
                "CODEX_HOME": str(home),
                "FAKE_CODEX_LOG": str(tmp_path / "requests.jsonl"),
            },
            config="",
            home=home,
            log_path=tmp_path / "app-server.log",
        )

    host = CodexHost(spec)
    yield host
    await host.shutdown(force=True)


def _session(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    codex: CodexHost,
    model: _Model,
    *,
    enabled: bool = True,
    default_model: str = "fake:model",
    code_model: str | None = None,
) -> ChatSessionLG:
    monkeypatch.setattr(
        conversation_session,
        "resolve_chat_model",
        lambda name, custom_providers=None: model,
    )
    monkeypatch.setattr(
        agent_assembly,
        "code_service",
        lambda settings: _Service(codex),
    )
    settings = Settings(  # type: ignore[call-arg]
        _env_file=None,
        default_model=default_model,
        workspace_root=tmp_path / "workspace",
        state_dir=tmp_path / "state",
        skills_dir=tmp_path / "skills",
        memory_path=tmp_path / "MEMORY.md",
        auto_title_threads=False,
        prompt_suggestions=False,
        folder_briefs=False,
        save_offers=False,
        default_permission_mode="manual",
        code_module_enabled=enabled,
        code_model=code_model,
    )
    folder = tmp_path / "workspace"
    folder.mkdir(parents=True, exist_ok=True)
    return ChatSessionLG(
        thread_id="t1",
        settings=settings,
        context_window_client=_ContextWindow(),
        custom_providers={},
        extra_tools=[],
        checkpointer=InMemorySaver(),
        hooks_config=empty_hooks_config(),
        enabled_skill_names=set(),
        workspace_root=folder,
    )


class _ContextWindow:
    def get_context_window(self, model: str) -> int:
        return 128000


async def _run(session: ChatSessionLG, socket: _Socket, text: str = "go") -> None:
    socket.session = session
    await session.handle_user_message(text, socket)  # type: ignore[arg-type]


def _code_result(socket: _Socket) -> Any:
    [result] = [r for r in socket.of("tool_result") if r["tool_name"] == CODE_TASK_TOOL]
    return result["result"]


def test_the_tool_and_its_gated_actions_come_with_the_setting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, codex: CodexHost
) -> None:
    on = _session(tmp_path, monkeypatch, codex, _Model(responses=[]))
    off = _session(tmp_path / "off", monkeypatch, codex, _Model(responses=[]), enabled=False)

    for name, risk in CODE_APPROVAL_RISKS.items():
        assert on._gated_tool_risks[name] == risk
        assert name not in off._gated_tool_risks


async def test_code_returns_the_first_error_and_partial_work_after_three_read_variants(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, codex: CodexHost
) -> None:
    session = _session(tmp_path, monkeypatch, codex, _Model(responses=_replies("retrycsv")))
    socket = _Socket()

    await asyncio.wait_for(_run(session, socket), 20)

    [task] = SubAgentTaskStore(tmp_path / "state").list_for_thread("t1")
    assert (task.status, task.tool_uses) == ("failed", 3)
    result = _code_result(socket)
    assert task.task_id in result and "tooling" in result
    assert "Could not read the CSV" in result and "partial.txt" in result
    assert "turn/interrupt" in (tmp_path / "requests.jsonl").read_text(encoding="utf-8")


async def test_a_command_is_refused_without_a_card(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, codex: CodexHost
) -> None:
    session = _session(tmp_path, monkeypatch, codex, _Model(responses=_replies("approve")))
    socket = _Socket(answer=lambda payload: True)

    await _run(session, socket)

    assert socket.of("approval_required") == []
    assert not (tmp_path / "workspace" / "made.txt").exists()
    assert "was declined" in _code_result(socket)
    [task] = SubAgentTaskStore(tmp_path / "state").list_for_thread("t1")
    entries = get_subagent_transcript(task.task_id)["entries"]  # type: ignore[index]
    [tool] = [e for e in entries if e["kind"] == "tool"]
    assert tool["is_error"] is True


async def test_an_approved_file_change_is_asked_on_the_card_and_then_made(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, codex: CodexHost
) -> None:
    session = _session(tmp_path, monkeypatch, codex, _Model(responses=_replies("file")))
    socket = _Socket(answer=lambda payload: True)

    await _run(session, socket)

    [card] = socket.of("approval_required")
    assert card["tool_name"] == "apply_code_change"
    assert card["subagent"] == "Make a file"
    assert (tmp_path / "workspace" / "notes.md").exists()
    assert "patched" in _code_result(socket)


async def test_nothing_the_run_says_or_spends_reaches_the_parents_chat(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, codex: CodexHost
) -> None:
    session = _session(tmp_path, monkeypatch, codex, _Model(responses=_replies("approve")))
    socket = _Socket(answer=lambda payload: True)

    await _run(session, socket)

    deltas = "".join(p["text"] for p in socket.of("agent_delta"))
    assert "ran it" not in deltas
    assert deltas == "done"
    assert socket.of("usage") == []


async def test_a_finished_command_is_no_longer_the_current_call(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, codex: CodexHost
) -> None:
    """Bug 384, for a code task: Codex works on after a command returns."""
    session = _session(tmp_path, monkeypatch, codex, _Model(responses=_replies("approve")))
    store = SubAgentTaskStore(tmp_path / "state")
    seen: list[tuple[str, str | None]] = []

    class _Watching(_Socket):
        async def send_json(self, payload: dict[str, Any]) -> None:
            await super().send_json(payload)
            if payload.get("type") == "subagents_changed":
                task = store.load(payload["task_id"])
                assert task is not None
                current = task.current_tool
                seen.append((task.status, current["tool_name"] if current else None))

    socket = _Watching(answer=lambda payload: True)
    session._live_websocket = socket  # type: ignore[assignment]
    await _run(session, socket)

    started = seen.index(("running", CODE_COMMAND_TOOL))
    assert ("running", None) in seen[started:]
    assert seen[-1] == ("succeeded", None)


async def test_a_declined_command_does_not_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, codex: CodexHost
) -> None:
    session = _session(tmp_path, monkeypatch, codex, _Model(responses=_replies("approve")))
    socket = _Socket(answer=lambda payload: False)

    await _run(session, socket)

    assert not (tmp_path / "workspace" / "made.txt").exists()
    assert "was declined" in _code_result(socket)


async def test_plan_mode_declines_the_run_without_asking(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, codex: CodexHost
) -> None:
    session = _session(tmp_path, monkeypatch, codex, _Model(responses=_replies("approve")))
    session._toggle_mode("plan")
    socket = _Socket(answer=lambda payload: True)

    await _run(session, socket)

    assert socket.of("approval_required") == []
    assert not (tmp_path / "workspace" / "made.txt").exists()


async def test_a_plain_read_of_the_folder_runs_without_a_card(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, codex: CodexHost
) -> None:
    session = _session(tmp_path, monkeypatch, codex, _Model(responses=_replies("read")))
    socket = _Socket(answer=lambda payload: False)

    await _run(session, socket)

    assert socket.of("approval_required") == []
    assert "ran it" in _code_result(socket)


async def test_a_model_codex_cant_use_gets_a_reason_and_no_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, codex: CodexHost
) -> None:
    session = _session(
        tmp_path,
        monkeypatch,
        codex,
        _Model(responses=_replies("approve")),
        default_model="anthropic:claude",
    )
    socket = _Socket(answer=lambda payload: True)

    await _run(session, socket)

    assert "Responses API" in _code_result(socket)
    assert "Settings > Code" in _code_result(socket)
    assert SubAgentTaskStore(tmp_path / "state").list_for_thread("t1") == []


async def test_the_code_model_setting_stands_in_for_a_chat_model_codex_cant_use(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, codex: CodexHost
) -> None:
    session = _session(
        tmp_path,
        monkeypatch,
        codex,
        _Model(responses=_replies("approve")),
        default_model="anthropic:claude",
        code_model="fake:model",
    )
    socket = _Socket(answer=lambda payload: True)

    await _run(session, socket)

    [record] = SubAgentTaskStore(tmp_path / "state").list_for_thread("t1")
    assert (record.status, record.model) == ("succeeded", "codex:model")


async def test_stop_ends_the_run_in_codex_too(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, codex: CodexHost
) -> None:
    session = _session(tmp_path, monkeypatch, codex, _Model(responses=_replies("hang")))
    socket = _Socket()
    turn = asyncio.create_task(_run(session, socket))
    log = tmp_path / "requests.jsonl"
    for _ in range(100):
        if log.exists() and "turn/start" in log.read_text():
            break
        await asyncio.sleep(0.05)

    session.request_stop()
    await asyncio.wait_for(turn, 20)

    # The run finishes stopping on its own -- Codex is interrupted and its
    # commands ended -- after the parent's turn has already returned.
    store = SubAgentTaskStore(tmp_path / "state")
    for _ in range(100):
        [task] = store.list_for_thread("t1")
        if task.status != "running":
            break
        await asyncio.sleep(0.05)
    assert task.status == "stopped"
    methods = [json.loads(line).get("method") for line in log.read_text().splitlines()]
    assert "turn/interrupt" in methods


async def test_stopping_a_run_from_the_panel_leaves_no_card_waiting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, codex: CodexHost
) -> None:
    session = _session(tmp_path, monkeypatch, codex, _Model(responses=_replies("file")))
    socket = _Socket()
    turn = asyncio.create_task(_run(session, socket))
    for _ in range(100):
        if socket.of("approval_required"):
            break
        await asyncio.sleep(0.05)
    [task] = SubAgentTaskStore(tmp_path / "state").list_for_thread("t1")

    stop_subagent_task(tmp_path / "state", task.task_id)
    await asyncio.wait_for(turn, 20)

    assert session._pending_approvals == {}
    assert SubAgentTaskStore(tmp_path / "state").load(task.task_id).status == "stopped"  # type: ignore[union-attr]
    assert not (tmp_path / "workspace" / "notes.md").exists()


async def test_each_file_change_asks_unless_the_task_was_allowed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, codex: CodexHost
) -> None:
    session = _session(tmp_path, monkeypatch, codex, _Model(responses=_replies("files")))
    socket = _Socket(answer=lambda payload: True)

    await _run(session, socket)

    assert len(socket.of("approval_required")) == 2


async def test_allowing_a_kind_of_action_for_the_task_stops_the_cards(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, codex: CodexHost
) -> None:
    session = _session(tmp_path, monkeypatch, codex, _Model(responses=_replies("files")))
    socket = _Socket(answer=lambda payload: True, scope="task")

    await _run(session, socket)

    assert len(socket.of("approval_required")) == 1
    assert (tmp_path / "workspace" / "notes2.md").exists()
    [(_, action)] = session._code_task_allowances
    assert action == "apply_code_change"


def _always_allow(tmp_path: Path, **policies: str) -> None:
    (tmp_path / "state").mkdir(parents=True, exist_ok=True)
    (tmp_path / "state" / "code_permissions.json").write_text(json.dumps(policies))


async def test_always_allowing_file_changes_in_settings_makes_them_without_cards(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, codex: CodexHost
) -> None:
    _always_allow(tmp_path, apply_code_change="allow")
    session = _session(tmp_path, monkeypatch, codex, _Model(responses=_replies("files")))
    socket = _Socket(answer=lambda payload: False)

    await _run(session, socket)

    assert socket.of("approval_required") == []
    assert (tmp_path / "workspace" / "notes2.md").exists()


async def test_plan_mode_still_declines_what_settings_always_allow(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, codex: CodexHost
) -> None:
    _always_allow(tmp_path, apply_code_change="allow")
    session = _session(tmp_path, monkeypatch, codex, _Model(responses=_replies("file")))
    session._toggle_mode("plan")
    socket = _Socket(answer=lambda payload: True)

    await _run(session, socket)

    assert not (tmp_path / "workspace" / "notes.md").exists()


def _records(tmp_path: Path) -> list[Any]:
    return sorted(
        SubAgentTaskStore(tmp_path / "state").list_for_thread("t1"), key=lambda r: r.started_at
    )


async def test_a_follow_up_carries_on_in_the_same_codex_thread(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, codex: CodexHost
) -> None:
    first = _session(tmp_path, monkeypatch, codex, _Model(responses=_replies("count one")))
    first_socket = _Socket()
    await _run(first, first_socket)
    [earlier] = _records(tmp_path)

    second = _session(
        tmp_path,
        monkeypatch,
        codex,
        _Model(responses=_replies("count two", continue_task=earlier.task_id)),
    )
    second_socket = _Socket()
    await _run(second, second_socket)
    _, later = _records(tmp_path)

    assert "turn 1" in _code_result(first_socket)
    assert f'continue_task="{earlier.task_id}"' in _code_result(first_socket)
    # The same thread, so it is the second turn of it.
    assert "turn 2" in _code_result(second_socket)
    assert (later.continues, later.codex_thread) == (earlier.task_id, earlier.codex_thread)
    assert earlier.codex_thread and earlier.continues == ""
    # The earlier record is left as the run it was.
    assert (earlier.status, earlier.result) == ("succeeded", "turn 1")


async def test_a_follow_up_to_a_thread_codex_lost_is_given_the_earlier_work(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, codex: CodexHost
) -> None:
    session = _session(tmp_path, monkeypatch, codex, _Model(responses=_replies("count one")))
    await _run(session, _Socket())
    [earlier] = _records(tmp_path)
    earlier.codex_thread = "thr-gone"
    SubAgentTaskStore(tmp_path / "state").save(earlier)

    again = _session(
        tmp_path,
        monkeypatch,
        codex,
        _Model(responses=_replies("count two", continue_task=earlier.task_id)),
    )
    await _run(again, _Socket())

    sent = [
        json.loads(line)
        for line in (tmp_path / "requests.jsonl").read_text().splitlines()
        if '"turn/start"' in line
    ]
    prompt = sent[-1]["params"]["input"][0]["text"]
    assert "count one" in prompt and "turn 1" in prompt and prompt.endswith("count two")
    assert _records(tmp_path)[-1].codex_thread != "thr-gone"


@pytest.mark.parametrize(
    "target",
    ["nope", "../state/x", "other-conversation", "running", "sibling-running", "never-started"],
)
async def test_a_follow_up_needs_a_finished_code_task_of_this_conversation(
    target: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, codex: CodexHost
) -> None:
    first = _session(tmp_path, monkeypatch, codex, _Model(responses=_replies("count one")))
    await _run(first, _Socket())
    [earlier] = _records(tmp_path)
    store = SubAgentTaskStore(tmp_path / "state")
    if target == "other-conversation":
        earlier.thread_id = "t2"
    elif target == "running":
        earlier.status = "running"
        # A run this process is driving, as opposed to one a restart cut off.
        monkeypatch.setitem(
            subagent_tasks._RUNNING, earlier.task_id, asyncio.get_running_loop().create_future()
        )
    elif target == "sibling-running":
        # Another task of the same Codex thread is working: whichever is
        # named, a second turn can't start in it.
        sibling = SubAgentTask(
            **{**earlier.__dict__, "task_id": "abcdef012345", "status": "running"}
        )
        store.save(sibling)
        monkeypatch.setitem(
            subagent_tasks._RUNNING, sibling.task_id, asyncio.get_running_loop().create_future()
        )
    elif target == "never-started":
        earlier.codex_thread = ""
    store.save(earlier)
    wanted = earlier.task_id if target not in ("nope", "../state/x") else target

    again = _session(
        tmp_path, monkeypatch, codex, _Model(responses=_replies("count two", continue_task=wanted))
    )
    socket = _Socket()
    await _run(again, socket)

    assert "turn 2" not in _code_result(socket)
    expected = {"other-conversation": 0, "sibling-running": 2}.get(target, 1)
    assert len(store.list_for_thread("t1")) == expected
    assert [r for r in store.list_for_thread("t1") if r.continues] == []


async def test_two_follow_ups_chosen_in_one_message_do_not_share_a_thread(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, codex: CodexHost
) -> None:
    first = _session(tmp_path, monkeypatch, codex, _Model(responses=_replies("count one")))
    await _run(first, _Socket())
    [earlier] = _records(tmp_path)
    calls = [
        {
            "name": CODE_TASK_TOOL,
            "args": {
                "description": f"Change {n}",
                "task": "count more",
                "continue_task": earlier.task_id,
            },
            "id": f"call_{n}",
        }
        for n in (1, 2)
    ]
    both = _Model(responses=[AIMessage(content="", tool_calls=calls), AIMessage(content="done")])
    session = _session(tmp_path, monkeypatch, codex, both)
    socket = _Socket()

    await _run(session, socket)

    results = [r["result"] for r in socket.of("tool_result")]
    assert sum("turn 2" in r for r in results) == 1
    assert sum("still running" in r for r in results) == 1
    assert len([r for r in _records(tmp_path) if r.continues]) == 1


async def test_the_panel_hears_of_a_code_task_before_codex_is_ready(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, codex: CodexHost
) -> None:
    session = _session(tmp_path, monkeypatch, codex, _Model(responses=_replies("approve")))
    release = asyncio.Event()

    class Slow(_Service):
        async def prepare(self) -> CodexHost:
            await release.wait()
            return await super().prepare()

    monkeypatch.setattr(agent_assembly, "code_service", lambda settings: Slow(codex))
    socket = _Socket(answer=lambda payload: True)
    socket.session = session
    session._live_websocket = socket  # type: ignore[assignment]
    turn = asyncio.create_task(session.handle_user_message("go", socket))  # type: ignore[arg-type]

    async def heard() -> None:
        while not [m for m in socket.of("subagents_changed") if m["status"] == "running"]:
            await asyncio.sleep(0.05)

    await asyncio.wait_for(heard(), 10)
    assert not release.is_set()
    release.set()
    await asyncio.wait_for(turn, 30)


def _thread_configs(tmp_path: Path) -> list[dict[str, Any]]:
    return [
        json.loads(line)["params"].get("config", {})
        for line in (tmp_path / "requests.jsonl").read_text().splitlines()
        if '"thread/start"' in line
    ]


async def test_the_conversations_variables_are_set_for_codexs_commands(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, codex: CodexHost
) -> None:
    in_environment(tmp_path / "state", "t1", variables={"REPORT_REGION": "north"})
    session = _session(tmp_path, monkeypatch, codex, _Model(responses=_replies("approve")))

    await _run(session, _Socket(answer=lambda payload: True))

    [config] = _thread_configs(tmp_path)
    assert config["shell_environment_policy"] == {"set": {"REPORT_REGION": "north"}}


async def test_a_conversation_with_no_variables_sets_none_for_codex(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, codex: CodexHost
) -> None:
    session = _session(tmp_path, monkeypatch, codex, _Model(responses=_replies("approve")))

    await _run(session, _Socket(answer=lambda payload: True))

    [config] = _thread_configs(tmp_path)
    assert "shell_environment_policy" not in config


def _sandbox_set_up(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(code_agent_module, "code_commands_allowed", lambda *args: True)
    monkeypatch.setattr(
        code_agent_module, "code_command_profile", lambda *args: ("coscribe-x", {"TEMP": "t"})
    )


def _started(tmp_path: Path) -> dict[str, Any]:
    [started] = [
        json.loads(line)["params"]
        for line in (tmp_path / "requests.jsonl").read_text().splitlines()
        if '"thread/start"' in line
    ]
    return started


@pytest.mark.parametrize("approved", [True, False])
async def test_the_sandboxs_commands_are_approved_once_for_the_task(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, codex: CodexHost, approved: bool
) -> None:
    _sandbox_set_up(monkeypatch)
    session = _session(tmp_path, monkeypatch, codex, _Model(responses=_replies("twice")))
    socket = _Socket(answer=lambda payload: approved)

    await _run(session, socket)

    [card] = socket.of("approval_required")
    assert card["tool_name"] == "run_code_command"
    started = _started(tmp_path)
    # Approved, Codex runs both commands in the sandbox without asking; declined, it runs
    # unsandboxed and its commands are refused.
    assert started.get("permissions") == ("coscribe-x" if approved else None)
    assert (tmp_path / "workspace" / "made2.txt").exists() is approved


async def test_an_approval_given_before_the_network_changed_does_not_hold(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, codex: CodexHost
) -> None:
    _sandbox_set_up(monkeypatch)
    session = _session(tmp_path, monkeypatch, codex, _Model(responses=_replies("approve")))

    def answer(payload: Any) -> bool:
        # While the card is open, the environment goes online.
        in_environment(tmp_path / "state", "t1", network={"mode": "full", "domains": []})
        return True

    await _run(session, _Socket(answer=answer))

    assert "permissions" not in _started(tmp_path)
    assert not (tmp_path / "workspace" / "made.txt").exists()


async def test_short_office_check_reads_seven_csv_rows_in_the_parent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, codex: CodexHost
) -> None:
    from coscribe.runtime_lg.agent import tool_name

    name = "明细.csv"
    call = {"name": "Read", "args": {"path": name}, "id": "verify"}
    model = _Model(
        responses=[AIMessage(content="", tool_calls=[call]), AIMessage(content="合计 28")]
    )
    session = _session(tmp_path, monkeypatch, codex, model)
    instructions = session._instructions
    assert "Keep short Office checks in this conversation" in instructions
    assert "Read a CSV" in instructions and "check whether a file exists" in instructions
    assert "code as the deliverable" in instructions and "iterative coding loop" in instructions
    tools = {tool_name(t): t for t in session._build_lg_tools(model)}
    for tool in ("Agent", CODE_TASK_TOOL):
        description = tools[tool].__doc__ or ""
        assert "short Office checks" in description and name not in description
    assert name not in instructions
    data = "项目,金额\n" + "".join(f"第{i}项,{i}\n" for i in range(1, 8))
    (tmp_path / "workspace" / name).write_text(data, encoding="utf-8")
    socket = _Socket()
    await _run(session, socket, "核对明细.csv 中的七笔金额，合计是不是 28？")
    [result] = socket.of("tool_result")
    assert result["tool_name"] == "Read" and data.strip() in result["result"]
    assert not SubAgentTaskStore(tmp_path / "state").list_for_thread("t1")
    assert not (tmp_path / "requests.jsonl").exists()

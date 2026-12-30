# ruff: noqa: E402
"""Web tests: switching model, plan mode, accept-edits, auto mode and the default mode."""

from pathlib import Path
from threading import Event
from typing import Any

import pytest
from dotenv import dotenv_values

pytest.importorskip("langgraph", reason="needs the langgraph_spike extra installed")

from langchain_core.messages import (
    AIMessage,
    ToolMessage,
)

from coscribe.conversation import session as conversation_session
from coscribe.conversation.chat_files import MadeFiles
from coscribe.conversation.thread_meta import ThreadMetaStore, ThreadModelStore
from coscribe.runtime_lg import resolve_chat_model
from coscribe.runtime_lg.audit import AuditLog
from coscribe.runtime_lg.effort import runs_as
from coscribe.web import app as web_app
from coscribe.web import session_start
from coscribe.web.routes.ws import NO_MODEL_MESSAGE

from .helpers import (
    FakeToolCallingChatModel,
    _client_lg,
    _flagged,
    _install_fake_keyring,
    _move_call,
    _receive_until,
    _settings,
    _start_mode,
    _tool_call,
    _verdict,
    _write_call,
)


def test_thread_list_answers_during_a_shared_session_build(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    started, release, expired = Event(), Event(), Event()
    builds = []
    original = web_app.ChatSessionLG

    def slow(**kwargs: Any) -> Any:
        builds.append(kwargs["thread_id"])
        started.set()
        if not release.wait(5):
            expired.set()
        return original(**kwargs)

    monkeypatch.setattr(web_app, "ChatSessionLG", slow)
    model = FakeToolCallingChatModel(responses=[AIMessage(content="ready")])
    with _client_lg(tmp_path, monkeypatch, model) as client:
        idle = client.get("/api/threads")
        assert idle.status_code == 200
        with client.websocket_connect("/ws/build") as first:
            try:
                assert started.wait(5)
                listing = client.get("/api/threads")
                assert not expired.is_set(), "the list could not run until construction returned"
                assert listing.status_code == 200 and listing.json() == idle.json()
                with client.websocket_connect("/ws/build") as second:
                    release.set()
                    assert first.receive_json()["type"] == "state"
                    assert second.receive_json()["type"] == "state"
                    assert second.receive_json()["type"] == "history"
                    second.send_json({"type": "user_message", "text": "hello"})
                    assert _receive_until(second, "agent_message")[-1]["text"] == "ready"
            finally:
                release.set()
    assert builds == ["build"]


def test_timeout_handoff_from_a_worker_notifies_the_open_chat_and_starts_supervision(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from types import SimpleNamespace

    from coscribe.tools.bookkeeping import background_tasks

    watched = Event()
    monkeypatch.setattr(background_tasks, "_watch", lambda *_: watched.set())
    monkeypatch.setattr(background_tasks, "_LIVE", {})
    command = SimpleNamespace(pid=123, loop=None, adopt=lambda _: None)
    model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, model) as client:
        with client.websocket_connect("/ws/handoff") as ws:
            assert ws.receive_json()["type"] == "state"
            assert ws.receive_json()["type"] == "history"
            # A timeout detaches from a synchronous tool with no loop of its own.
            task_id = background_tasks.adopt_running_command(
                tmp_path / "state", "handoff", command, "python", "Check rows", None
            )
            assert watched.wait(5)
            assert command.loop is not None
            assert ws.receive_json() == {
                "type": "background_tasks_changed",
                "task_id": task_id,
                "status": "running",
            }


def test_configured_model_names_do_not_resolve_provider_keys(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    provider = web_app.BUILTIN_PROVIDERS[0]
    env = {provider["api_key_env"]: "configured", provider["models_env"]: "chosen"}
    monkeypatch.setattr(web_app, "dotenv_values", lambda _: env)
    monkeypatch.setattr(
        web_app, "env_resolve_secret_for_display", lambda _: pytest.fail("key read")
    )
    config = tmp_path / "providers.json"
    config.write_text(
        '{"providers":{"custom":{"models":["own"],"api_key":{"keyring_ref":"name"}}}}',
        encoding="utf-8",
    )
    monkeypatch.setattr(web_app, "resolve_secret", lambda _: pytest.fail("key read"))
    settings = _settings(tmp_path, providers_config_path=config)
    assert web_app._configured_models(settings) == [f"{provider['key']}:chosen", "custom:own"]


def test_slow_session_start_hook_does_not_hold_history_or_settings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    hooks = tmp_path / "hooks.json"
    hooks.write_text('{"SessionStart":["slow-hook"]}', encoding="utf-8")
    started, release, finished = Event(), Event(), Event()

    def run_hook(command: str, payload: dict[str, str]) -> None:
        assert command == "slow-hook"
        assert payload["thread_id"] == "slow_hook"
        started.set()
        try:
            # Deadlock guard only. The hook starts before the first state is sent.
            # Assert ordering on the client thread even if the worker times out.
            assert release.wait(30)
        finally:
            finished.set()

    monkeypatch.setattr(session_start, "run_hook", run_hook)
    model = FakeToolCallingChatModel(responses=[AIMessage(content="ready")])
    with _client_lg(tmp_path, monkeypatch, model, hooks_config_path=hooks) as client:
        with client.websocket_connect("/ws/slow_hook") as ws:
            try:
                # The socket is accepted before the session and tool schemas are built.
                # The first state tells us the hook has been scheduled.
                assert ws.receive_json()["type"] == "state"
                assert started.wait(5)
                assert ws.receive_json()["type"] == "history"
                assert client.get("/api/providers").status_code == 200
                assert not finished.is_set()
            finally:
                release.set()
            assert finished.wait(5)
            ws.send_json({"type": "user_message", "text": "hello"})
            assert _receive_until(ws, "agent_message")[-1]["text"] == "ready"


def test_switch_model_rebuilds_the_graph_and_reports_the_new_model(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_model_a = FakeToolCallingChatModel(responses=[AIMessage(content="hi from A")])
    fake_model_b = FakeToolCallingChatModel(responses=[AIMessage(content="hi from B")])
    models = {"fake:model": fake_model_a, "fake:model-b": fake_model_b}
    with _client_lg(tmp_path, monkeypatch, fake_model_a) as client:
        # Must be set *after* entering _client_lg -- its own body sets a
        # default stub for resolve_chat_model on entry, which would
        # otherwise overwrite this one (same gotcha as
        # connect_one_mcp_server_lg elsewhere in this file).
        monkeypatch.setattr(
            conversation_session,
            "resolve_chat_model",
            lambda model, custom_providers=None: models[model],
        )
        with client.websocket_connect("/ws/t_switch") as ws:
            state = ws.receive_json()
            ws.receive_json()  # history
            assert state["model"] == "fake:model"

            ws.send_json({"type": "switch_model", "model": "fake:model-b"})
            switched_state = ws.receive_json()
            assert switched_state["type"] == "state"
            assert switched_state["model"] == "fake:model-b"

            ws.send_json({"type": "user_message", "text": "hello"})
            messages = _receive_until(ws, "tasks_changed")

    agent_message = next(m for m in messages if m["type"] == "agent_message")
    assert agent_message["text"] == "hi from B"


def test_a_reopened_conversation_keeps_its_model_after_a_restart_and_a_new_one_takes_the_default(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_model = FakeToolCallingChatModel(responses=[AIMessage(content="unused")])
    monkeypatch.setattr(
        web_app, "_configured_models", lambda settings: ["fake:model", "fake:model-b"]
    )
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        with client.websocket_connect("/ws/t_keep") as ws:
            ws.receive_json()  # state
            ws.receive_json()  # history
            ws.send_json({"type": "switch_model", "model": "fake:model-b", "effort": "high"})
            assert ws.receive_json()["model"] == "fake:model-b"

    # A second app on the same state dir is the server started again.
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        with client.websocket_connect("/ws/t_keep") as ws:
            reopened = ws.receive_json()
        with client.websocket_connect("/ws/t_new") as ws:
            new = ws.receive_json()

    assert (reopened["model"], reopened["effort"]) == ("fake:model-b", "high")
    assert (new["model"], new["effort"]) == ("fake:model", "medium")


def test_a_saved_model_no_longer_turned_on_opens_on_the_default_and_deleting_forgets_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_model = FakeToolCallingChatModel(responses=[AIMessage(content="unused")])
    turned_on = ["fake:model", "fake:model-b"]
    monkeypatch.setattr(web_app, "_configured_models", lambda settings: list(turned_on))
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        with client.websocket_connect("/ws/t_gone") as ws:
            ws.receive_json()  # state
            ws.receive_json()  # history
            ws.send_json({"type": "switch_model", "model": "fake:model-b"})
            ws.receive_json()

    turned_on.remove("fake:model-b")
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        with client.websocket_connect("/ws/t_gone") as ws:
            assert ws.receive_json()["model"] == "fake:model"

    store = ThreadModelStore(tmp_path / "state")
    assert store.get("t_gone") == ("fake:model-b", "medium")
    ThreadMetaStore(tmp_path / "state").delete("t_gone")
    assert store.get("t_gone") is None


def test_a_switch_rolled_back_by_a_failed_state_send_saves_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_model = FakeToolCallingChatModel(responses=[AIMessage(content="unused")])

    async def send_state_fails(*_: object, **__: object) -> None:
        raise RuntimeError("tab went away")

    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        with client.websocket_connect("/ws/t_rollback") as ws:
            ws.receive_json()  # state
            ws.receive_json()  # history
            monkeypatch.setattr(conversation_session.ChatSessionLG, "send_state", send_state_fails)
            ws.send_json({"type": "switch_model", "model": "fake:model-b"})
            assert ws.receive_json()["type"] == "error"

    assert ThreadModelStore(tmp_path / "state").get("t_rollback") is None


def test_a_saved_model_that_no_longer_resolves_opens_on_the_default(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_model = FakeToolCallingChatModel(responses=[AIMessage(content="unused")])
    monkeypatch.setattr(web_app, "_configured_models", lambda settings: ["fake:model", "fake:old"])
    ThreadModelStore(tmp_path / "state").set("t_old", "fake:old", "medium")

    def resolve(model: str, custom_providers: object = None) -> FakeToolCallingChatModel:
        if model == "fake:old":
            raise ValueError("no such model")
        return fake_model

    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        monkeypatch.setattr(conversation_session, "resolve_chat_model", resolve)
        with client.websocket_connect("/ws/t_old") as ws:
            assert ws.receive_json()["model"] == "fake:model"


def test_switch_model_with_an_effort_rebuilds_the_model_at_that_level_and_refuses_an_unknown_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_model = FakeToolCallingChatModel(responses=[AIMessage(content="hi")])
    levels_asked: list[str] = []

    def for_conversation(
        model: object, thread_id: str, effort: str, *_: object
    ) -> tuple[object, str | None, tuple[str, ...]]:
        levels_asked.append(effort)
        return model, runs_as(effort, ("low", "high")), ("low", "high")

    monkeypatch.setattr(conversation_session, "for_conversation", for_conversation)
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        with client.websocket_connect("/ws/t_effort") as ws:
            state = ws.receive_json()
            ws.receive_json()  # history
            assert (state["effort"], state["effort_runs_as"]) == ("medium", "low")
            assert state["effort_levels"] == ["low", "high"]

            ws.send_json({"type": "switch_model", "model": "fake:model", "effort": "ultra"})
            changed = ws.receive_json()
            assert (changed["effort"], changed["effort_runs_as"]) == ("ultra", "high")

            ws.send_json({"type": "switch_model", "model": "fake:model", "effort": "huge"})
            assert ws.receive_json()["type"] == "error"

            ws.send_json({"type": "user_message", "text": "hello"})
            messages = _receive_until(ws, "tasks_changed")

    assert levels_asked[-1] == "huge"
    assert next(m for m in messages if m["type"] == "agent_message")["text"] == "hi"


def test_plan_mode_toggle_updates_state(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fake_model = FakeToolCallingChatModel(responses=[AIMessage(content="unused")])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        with client.websocket_connect("/ws/t4") as ws:
            ws.receive_json()  # state
            ws.receive_json()  # history
            ws.send_json({"type": "user_message", "text": "/plan"})
            state = ws.receive_json()
            assert state == {
                "type": "state",
                "plan_mode": True,
                "accept_edits": False,
                "model": "fake:model",
                "effort": "medium",
                "effort_runs_as": None,
                "effort_levels": None,
                "context_window": 128_000,
                "enabled_skills": [
                    "Dashboard",
                    "Design",
                    "Docs",
                    "Excel Spreadsheets",
                    "PPTX Editing",
                    "PPTX Pages",
                    "PPTX Slides",
                    "Skill Creator",
                    "Word Documents",
                    "pdf-forms",
                ],
                "workspace_root": str(tmp_path / "workspace"),
                "workspace_explicit": False,
                "workspace_update": None,
                "folders": [],
                "environment": "default",
                "connector_tools": [],
                "auto_mode": False,
                "bypass_mode": False,
                "allow_bypass_mode": False,
            }
            ws.send_json({"type": "user_message", "text": "/plan"})
            state = ws.receive_json()
            assert state["plan_mode"] is False


def test_accept_edits_toggle_updates_state(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fake_model = FakeToolCallingChatModel(responses=[AIMessage(content="unused")])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        with client.websocket_connect("/ws/t4b") as ws:
            ws.receive_json()  # state
            ws.receive_json()  # history
            ws.send_json({"type": "user_message", "text": "/accept-edits"})
            state = ws.receive_json()
            assert state["accept_edits"] is True


def test_plan_mode_blocks_write_file_without_asking(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    call = _tool_call("call_1", "Write", {"path": "note.txt", "content": "hi"})
    fake_model = FakeToolCallingChatModel(
        responses=[
            AIMessage(content="", tool_calls=[call]),
            AIMessage(content="blocked"),
        ]
    )
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        with client.websocket_connect("/ws/t4c") as ws:
            ws.receive_json()  # state
            ws.receive_json()  # history
            ws.send_json({"type": "user_message", "text": "/plan"})
            ws.receive_json()  # state (plan_mode: True)

            ws.send_json({"type": "user_message", "text": "write hi to note.txt"})
            messages = _receive_until(ws, "tasks_changed")

    types = [m["type"] for m in messages]
    assert "approval_required" not in types
    agent_message = next(m for m in messages if m["type"] == "agent_message")
    assert agent_message["text"] == "blocked"

    entries = AuditLog(tmp_path / "state").read_all()
    assert len(entries) == 1
    assert entries[0].decision == "reject"
    assert entries[0].reason == "plan_mode"
    assert not (tmp_path / "workspace" / "note.txt").exists()


def test_the_model_turns_plan_mode_on_and_its_next_write_is_refused_without_asking(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    enter = _tool_call("call_1", "EnterPlanMode", {})
    write = _tool_call("call_2", "Write", {"path": "note.txt", "content": "hi"})
    again = _tool_call("call_3", "EnterPlanMode", {})
    fake_model = FakeToolCallingChatModel(
        responses=[
            AIMessage(content="", tool_calls=[enter]),
            AIMessage(content="", tool_calls=[write]),
            AIMessage(content="", tool_calls=[again]),
            AIMessage(content="planning"),
        ]
    )
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        with client.websocket_connect("/ws/t_enter_plan") as ws:
            ws.receive_json()  # state
            ws.receive_json()  # history
            ws.send_json({"type": "user_message", "text": "rework every deck"})
            messages = _receive_until(ws, "tasks_changed")

    types = [m["type"] for m in messages]
    assert "approval_required" not in types
    assert any(m["type"] == "state" and m["plan_mode"] for m in messages)
    results = [m for m in fake_model.received[-1] if isinstance(m, ToolMessage)]
    assert str(results[0].content).startswith("Plan mode is on. Reading, searching")
    assert "Plan mode is active (read-only)" in str(results[1].content)
    assert str(results[2].content).startswith("Plan mode is already on. Reading, searching")
    assert not (tmp_path / "workspace" / "note.txt").exists()


def test_accept_edits_auto_approves_without_asking(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    call = _tool_call("call_1", "Write", {"path": "note.txt", "content": "hi"})
    fake_model = FakeToolCallingChatModel(
        responses=[
            AIMessage(content="", tool_calls=[call]),
            AIMessage(content="done"),
        ]
    )
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        with client.websocket_connect("/ws/t4d") as ws:
            ws.receive_json()  # state
            ws.receive_json()  # history
            ws.send_json({"type": "user_message", "text": "/accept-edits"})
            ws.receive_json()  # state (accept_edits: True)

            ws.send_json({"type": "user_message", "text": "write hi to note.txt"})
            messages = _receive_until(ws, "tasks_changed")

    types = [m["type"] for m in messages]
    assert "approval_required" not in types
    agent_message = next(m for m in messages if m["type"] == "agent_message")
    assert agent_message["text"] == "done"
    assert (tmp_path / "workspace" / "note.txt").read_text() == "hi"

    entries = AuditLog(tmp_path / "state").read_all()
    assert len(entries) == 1
    assert entries[0].decision == "approve"
    assert entries[0].reason == "accept_edits"


def test_accept_edits_still_asks_before_running_code_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = _tool_call("c1", "RunPython", {"script": "print(1)", "description": "print"})
    fake_model = FakeToolCallingChatModel(
        responses=[AIMessage(content="", tool_calls=[run]), AIMessage(content="done")]
    )
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        with client.websocket_connect("/ws/t_accept_exec") as ws:
            _start_mode(ws, "/accept-edits")
            ws.send_json({"type": "user_message", "text": "run it"})
            approval = _receive_until(ws, "approval_required")[-1]
            ws.send_json({"type": "approval_response", "id": approval["id"], "approved": False})
            messages = _receive_until(ws, "tasks_changed")

    assert approval["tool_name"] == "RunPython"
    refusal = str(fake_model.received[-1][-1].content)
    assert refusal.startswith("User rejected the tool call for `RunPython` with id c1.")
    detail = next(m for m in messages if m["type"] == "tool_result")
    assert detail["is_error"] and detail["result"] == refusal


def test_auto_mode_runs_what_the_reviewer_allows_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_model = FakeToolCallingChatModel(
        responses=[
            AIMessage(content="", tool_calls=[_move_call("c1", "draft.txt", "note.txt")]),
            _flagged(),
            _verdict("allow", "renaming the note the user asked for"),
            AIMessage(content="done"),
        ]
    )
    (tmp_path / "workspace").mkdir(exist_ok=True)
    (tmp_path / "workspace" / "draft.txt").write_text("hi")
    # The conversation made the draft: a move of the person's own file goes to them (0073).
    MadeFiles(tmp_path / "state", "t_auto_allow").wrote(
        (tmp_path / "workspace" / "draft.txt").resolve(), True
    )
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        with client.websocket_connect("/ws/t_auto_allow") as ws:
            state = _start_mode(ws, "/auto")
            ws.send_json({"type": "user_message", "text": "rename the draft to note.txt"})
            messages = _receive_until(ws, "tasks_changed")

    assert state["auto_mode"] is True
    assert not any(m["type"] == "approval_required" for m in messages)
    assert (tmp_path / "workspace" / "note.txt").read_text() == "hi"
    review_request = str(fake_model.received[2][-1].content)
    assert "MoveFile(" in review_request
    assert "rename the draft to note.txt" in review_request


def test_auto_mode_writes_a_file_without_asking_its_reviewer_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_model = FakeToolCallingChatModel(
        responses=[
            AIMessage(content="", tool_calls=[_write_call("c1", "note.txt")]),
            AIMessage(content="done"),
        ]
    )
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        with client.websocket_connect("/ws/t_auto_edit") as ws:
            _start_mode(ws, "/auto")
            ws.send_json({"type": "user_message", "text": "write the note"})
            messages = _receive_until(ws, "tasks_changed")

    assert not any(m["type"] == "approval_required" for m in messages)
    assert (tmp_path / "workspace" / "note.txt").read_text() == "hi"
    assert not any("You review one action" in str(call[0].content) for call in fake_model.received)
    assert [e.reason for e in AuditLog(tmp_path / "state").read_all()] == ["auto_mode_edit"]


@pytest.mark.parametrize(
    ("call", "prompt", "reason"),
    [
        (
            _move_call("c1", "draft.txt", "old.txt"),
            "overwrite old.txt",
            "old.txt existed before this conversation.",
        ),
        (
            _tool_call(
                "c1",
                "RunPython",
                {"script": "render('intake-form.pdf', '/tmp/page.png')", "description": "render"},
            ),
            "Save just page 1 of intake-form.pdf as page-1-form.pdf.",
            "The temporary render would be outside the workspace.",
        ),
    ],
)
def test_auto_mode_refuses_what_the_reviewer_blocks_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, call: Any, prompt: str, reason: str
) -> None:
    fake_model = FakeToolCallingChatModel(
        responses=[
            AIMessage(content="", tool_calls=[call]),
            _flagged(),
            _verdict("block", reason),
            AIMessage(content="I'll ask first."),
        ]
    )
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        with client.websocket_connect("/ws/t_auto_block") as ws:
            _start_mode(ws, "/auto")
            ws.send_json({"type": "user_message", "text": prompt})
            messages = _receive_until(ws, "tasks_changed")

    assert not any(m["type"] == "approval_required" for m in messages)
    assert not (tmp_path / "workspace" / "old.txt").exists()
    refusal = str(fake_model.received[3][-1].content)
    assert refusal.startswith(f"Auto mode blocked this: {reason}")
    detail = next(m for m in messages if m["type"] == "tool_result")
    assert detail["is_error"] and detail["result"] == refusal


def test_auto_mode_asks_after_three_blocks_in_a_row_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_model = FakeToolCallingChatModel(
        responses=[
            AIMessage(content="", tool_calls=[_move_call("c1", "draft.txt", "a.txt")]),
            _flagged(),
            _verdict("block", "no"),
            AIMessage(content="", tool_calls=[_move_call("c2", "draft.txt", "b.txt")]),
            _flagged(),
            _verdict("block", "no"),
            AIMessage(content="", tool_calls=[_move_call("c3", "draft.txt", "c.txt")]),
            _flagged(),
            _verdict("block", "still no"),
            AIMessage(content="done"),
        ]
    )
    (tmp_path / "workspace").mkdir(exist_ok=True)
    (tmp_path / "workspace" / "draft.txt").write_text("hi")
    MadeFiles(tmp_path / "state", "t_auto_fallback").wrote(
        (tmp_path / "workspace" / "draft.txt").resolve(), True
    )
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        with client.websocket_connect("/ws/t_auto_fallback") as ws:
            _start_mode(ws, "/auto")
            ws.send_json({"type": "user_message", "text": "write the files"})
            approval = _receive_until(ws, "approval_required")[-1]
            ws.send_json({"type": "approval_response", "id": approval["id"], "approved": True})
            _receive_until(ws, "tasks_changed")

    assert approval["arguments"]["destination"] == "c.txt"
    assert "still no" in approval["reviewer_note"]
    assert (tmp_path / "workspace" / "c.txt").exists()
    assert not (tmp_path / "workspace" / "a.txt").exists()


def test_approving_a_plan_leaves_plan_mode_for_auto_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    exit_plan = _tool_call("c1", "ExitPlanMode", {"plan": "1. Write note.txt"})
    fake_model = FakeToolCallingChatModel(
        responses=[AIMessage(content="", tool_calls=[exit_plan]), AIMessage(content="On it.")]
    )
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        with client.websocket_connect("/ws/t_plan_exit") as ws:
            _start_mode(ws, "/plan")
            ws.send_json({"type": "user_message", "text": "plan the note"})
            plan = _receive_until(ws, "plan_ready")[-1]
            ws.send_json({"type": "question_response", "id": plan["id"], "answer": "auto"})
            messages = _receive_until(ws, "tasks_changed")

    assert plan["plan"] == "1. Write note.txt"
    state = next(m for m in messages if m["type"] == "state")
    assert (state["plan_mode"], state["auto_mode"]) == (False, True)
    result = str(fake_model.received[1][-1].content)
    assert "approved the plan and switched to auto mode" in result


def test_a_plan_outside_plan_mode_is_carried_out_with_the_edited_task_list_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    steps = [
        _tool_call("c1", "TaskCreate", {"content": "Read the notes"}),
        _tool_call("c2", "TaskCreate", {"content": "Write a summary"}),
    ]
    exit_plan = _tool_call("c3", "ExitPlanMode", {"plan": "1. Read\n2. Write"})
    fake_model = FakeToolCallingChatModel(
        responses=[
            AIMessage(content="", tool_calls=steps),
            AIMessage(content="", tool_calls=[exit_plan]),
            AIMessage(content="On it."),
            # The end-of-turn check hands the open tasks back once.
            AIMessage(content="Still on it."),
        ]
    )
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        with client.websocket_connect("/ws/t_plan_edit") as ws:
            ws.receive_json()
            ws.send_json({"type": "user_message", "text": "summarize the notes"})
            plan = _receive_until(ws, "plan_ready")[-1]
            edited = [{"id": "2", "content": "Write a one-page summary"}, {"content": "Send it"}]
            ws.send_json(
                {"type": "question_response", "id": plan["id"], "answer": "manual", "tasks": edited}
            )
            _receive_until(ws, "tasks_changed")

    result = str(fake_model.received[2][-1].content)
    assert "will approve each change as you go" in result
    assert result.endswith(
        '[{"id": "2", "content": "Write a one-page summary", "status": "pending"}, '
        '{"id": "3", "content": "Send it", "status": "pending"}]'
    )


def test_a_new_conversation_starts_in_the_default_mode_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake_model, default_permission_mode="auto") as client:
        with client.websocket_connect("/ws/t_default_auto") as ws:
            chat = ws.receive_json()
            assert ws.receive_json() == {"type": "history", "entries": [], "has_older": False}
        with client.websocket_connect("/ws/scheduled-trig_x-run1") as ws:
            run = ws.receive_json()
            assert ws.receive_json() == {"type": "history", "entries": [], "has_older": False}

    assert (chat["plan_mode"], chat["accept_edits"], chat["auto_mode"]) == (False, False, True)
    assert (run["plan_mode"], run["accept_edits"], run["auto_mode"]) == (False, False, False)


def test_the_default_mode_is_set_live_and_checked_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("", encoding="utf-8")
    fake_model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        bad = client.post(
            "/api/config", json={"updates": {"COSCRIBE_DEFAULT_PERMISSION_MODE": "yolo"}}
        )
        good = client.post(
            "/api/config", json={"updates": {"COSCRIBE_DEFAULT_PERMISSION_MODE": "plan"}}
        )
        with client.websocket_connect("/ws/t_default_plan") as ws:
            state = ws.receive_json()

    assert "COSCRIBE_DEFAULT_PERMISSION_MODE" in bad.json()["rejected"]
    assert good.json()["restart_required"] is False
    assert state["plan_mode"] is True


def test_modes_are_one_at_a_time_lg(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fake_model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        with client.websocket_connect("/ws/t_modes") as ws:
            plan = _start_mode(ws, "/plan")
            ws.send_json({"type": "user_message", "text": "/auto"})
            auto = ws.receive_json()
            ws.send_json({"type": "user_message", "text": "/auto"})
            manual = ws.receive_json()

    assert (plan["plan_mode"], plan["auto_mode"]) == (True, False)
    assert (auto["plan_mode"], auto["accept_edits"], auto["auto_mode"]) == (False, False, True)
    assert (manual["plan_mode"], manual["accept_edits"], manual["auto_mode"]) == (
        False,
        False,
        False,
    )


def test_a_page_opening_mid_turn_is_told_when_the_turn_started(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    call = _tool_call("call_1", "Write", {"path": "note.txt", "content": "hi"})
    fake_model = FakeToolCallingChatModel(
        responses=[AIMessage(content="", tool_calls=[call]), AIMessage(content="done")]
    )
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        with client.websocket_connect("/ws/t_timer") as ws:
            first = ws.receive_json()
            ws.receive_json()  # history
            ws.send_json({"type": "user_message", "text": "write hi to note.txt"})
            assert ws.receive_json()["type"] == "approval_required"
            # The newest tab is the live one, so the turn is ended from it.
            with client.websocket_connect("/ws/t_timer") as again:
                mid_turn = again.receive_json()
                again.send_json({"type": "stop"})
                _receive_until(again, "tasks_changed")

    assert "turn_started_at" not in first
    assert mid_turn["turn_in_flight"] is True
    assert mid_turn["turn_started_at"] > 1_700_000_000_000


def test_a_conversation_opened_before_any_provider_takes_the_first_one_added(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _install_fake_keyring(monkeypatch)
    for key in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GEMINI_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("", encoding="utf-8")
    fake_model = FakeToolCallingChatModel(responses=[AIMessage(content="hi")])
    with _client_lg(tmp_path, monkeypatch, fake_model, default_model="") as client:
        monkeypatch.setattr(
            conversation_session,
            "resolve_chat_model",
            lambda model, custom_providers=None: fake_model if model else resolve_chat_model(""),
        )
        with client.websocket_connect("/ws/t_no_model") as ws:
            assert ws.receive_json()["model"] == ""
            ws.receive_json()  # history

            ws.send_json({"type": "user_message", "text": "hello"})
            assert ws.receive_json() == {"type": "error", "message": NO_MODEL_MESSAGE}

            added = client.post(
                "/api/providers",
                json={"name": "gemini", "api_key": "g-key", "default_model": "gemini-x"},
            )
            assert added.json()["rejected"] == {}

            ws.send_json({"type": "user_message", "text": "hello"})
            messages = _receive_until(ws, "tasks_changed")

    assert messages[0]["type"] == "state"
    assert messages[0]["model"] == "gemini:gemini-x"
    assert any(m["type"] == "agent_message" and m["text"] == "hi" for m in messages)
    assert dotenv_values(tmp_path / ".env")["COSCRIBE_DEFAULT_MODEL"] == "gemini:gemini-x"


def test_a_missing_default_provider_does_not_block_chat_or_settings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    default = "deepseek:deepseek-flash"
    env_path = tmp_path / ".env"
    env_path.write_text(f"COSCRIBE_DEFAULT_MODEL={default}\n", encoding="utf-8")
    fake_model = FakeToolCallingChatModel(responses=[AIMessage(content="Provider restored.")])

    def model_for_test(model: str, custom_providers: dict[str, dict[str, str]] | None = None):
        if model == default and custom_providers and "deepseek" in custom_providers:
            return fake_model
        return resolve_chat_model(model, custom_providers)

    with _client_lg(tmp_path, monkeypatch, fake_model, default_model=default) as client:
        monkeypatch.setattr(conversation_session, "resolve_chat_model", model_for_test)
        with client.websocket_connect("/ws/t_missing_deepseek") as ws:
            state = ws.receive_json()
            assert state["type"] == "state" and state["model"] == ""
            assert ws.receive_json()["type"] == "history"
            assert client.get("/api/providers").json() == {}

            ws.send_json({"type": "user_message", "text": "wait for the provider"})
            assert ws.receive_json()["type"] == "error"
            ws.send_json({"type": "edit_message", "index": 0, "text": "wait for the provider"})
            assert ws.receive_json()["type"] == "error"
            assert ws.receive_json()["type"] == "history"
            assert fake_model.i == 0

            added = client.post(
                "/api/providers",
                json={
                    "name": "deepseek",
                    "base_url": "https://api.deepseek.com/v1",
                    "api_key": "test-key",
                    "default_model": "deepseek-flash",
                },
            )
            assert added.json()["rejected"] == {}
            ws.send_json({"type": "user_message", "text": "hello"})
            messages = _receive_until(ws, "tasks_changed")

    assert messages[0]["type"] == "state" and messages[0]["model"] == default
    assert any(m["type"] == "agent_message" and m["text"] == "Provider restored." for m in messages)
    assert dotenv_values(env_path)["COSCRIBE_DEFAULT_MODEL"] == default


def test_a_default_openai_model_without_credentials_still_sends_history(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").touch()
    for key in ("OPENAI_API_KEY", "OPENAI_ADMIN_KEY"):
        monkeypatch.delenv(key, raising=False)

    with _client_lg(
        tmp_path,
        monkeypatch,
        FakeToolCallingChatModel(responses=[]),
        default_model="openai:gpt-test",
    ) as client:
        monkeypatch.setattr(conversation_session, "resolve_chat_model", resolve_chat_model)
        with client.websocket_connect("/ws/t_missing_credentials") as ws:
            assert ws.receive_json()["model"] == ""
            assert ws.receive_json()["type"] == "history"
            assert client.get("/api/providers").status_code == 200


@pytest.mark.parametrize(
    "command, field, allow_bypass, changed",
    [
        ("/plan", "plan_mode", False, True),
        ("/accept-edits", "accept_edits", False, True),
        ("/auto", "auto_mode", False, True),
        ("/bypass", "bypass_mode", True, True),
        ("/bypass", "bypass_mode", False, False),
    ],
)
def test_explicit_mode_change_receipt_survives_rejoin_without_second_toggle(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    command: str,
    field: str,
    allow_bypass: bool,
    changed: bool,
) -> None:
    """Only the existing authorized state change consumes the request."""
    model = FakeToolCallingChatModel(responses=[])
    settled = Event()
    original = conversation_session.ChatSessionLG.finish_send_request

    async def finishing(self, request_id, origin, *, completed):
        await original(self, request_id, origin, completed=completed)
        settled.set()

    monkeypatch.setattr(conversation_session.ChatSessionLG, "finish_send_request", finishing)
    path = "/ws/mode-receipt?identity=1"
    frame = {"type": "user_message", "text": command, "request_id": "one"}
    with _client_lg(tmp_path, monkeypatch, model, allow_bypass_mode=allow_bypass) as client:
        # Simulate a send lost before the server saw it: no frame, no mode change.
        with client.websocket_connect(path) as ws:
            _receive_until(ws, "history")
        with client.websocket_connect(path) as ws:
            opening = _receive_until(ws, "state")[-1]
            history = _receive_until(ws, "history")[-1]
            assert opening[field] is False
            assert "one" not in history["pending_requests"]
            assert "one" not in history.get("handled_requests", [])
            assert "one" not in history["saved_requests"]
            # The person explicitly sends the returned draft. No tools/model run.
            ws.send_json(frame)
            state = _receive_until(ws, "state")[-1]
            assert state[field] is changed
            assert settled.wait(10)
        with client.websocket_connect(path) as ws:
            state = _receive_until(ws, "state")[-1]
            history = _receive_until(ws, "history")[-1]
            assert state[field] is changed
            assert "one" not in history["pending_requests"]
            assert "one" not in history["saved_requests"]
            assert ("one" in history.get("handled_requests", [])) is changed
            # A repeated frame is not another explicit decision.
            ws.send_json(frame)
            state = _receive_until(ws, "state")[-1]
            repeated = _receive_until(ws, "history")[-1]
            assert state[field] is changed
            assert ("one" in repeated.get("handled_requests", [])) is changed
            if changed:
                # A genuinely new, explicit request retains existing toggle-off semantics.
                settled.clear()
                ws.send_json({**frame, "request_id": "two"})
                state = _receive_until(ws, "state")[-1]
                assert state[field] is False
                assert settled.wait(10)
                receipt = _receive_until(ws, "tasks_changed")[-1]
                assert receipt["handled_request_id"] == "two"
        assert model.received == []


def test_mode_receipt_is_not_exposed_by_withheld_history(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    model = FakeToolCallingChatModel(responses=[])
    settled, withheld = Event(), Event()
    original_finish = conversation_session.ChatSessionLG.finish_send_request
    original_scope = conversation_session.ChatSessionLG.history_scope

    async def finishing(self, request_id, origin, *, completed):
        await original_finish(self, request_id, origin, completed=completed)
        settled.set()

    def scope(self):
        # Simulate the existing history visibility boundary, not a grant change.
        return None if withheld.is_set() else original_scope(self)

    monkeypatch.setattr(conversation_session.ChatSessionLG, "finish_send_request", finishing)
    monkeypatch.setattr(conversation_session.ChatSessionLG, "history_scope", scope)
    path = "/ws/mode-receipt-withheld?identity=1"
    with _client_lg(tmp_path, monkeypatch, model) as client:
        with client.websocket_connect(path) as ws:
            _receive_until(ws, "history")
            ws.send_json({"type": "user_message", "text": "/auto", "request_id": "one"})
            assert _receive_until(ws, "state")[-1]["auto_mode"] is True
            assert settled.wait(10)
        withheld.set()
        with client.websocket_connect(path) as ws:
            hidden = _receive_until(ws, "history")[-1]
            assert "handled_requests" not in hidden
            assert "pending_requests" not in hidden
            assert "saved_requests" not in hidden
        withheld.clear()
        with client.websocket_connect(path) as ws:
            visible = _receive_until(ws, "history")[-1]
            assert visible["handled_requests"] == ["one"]
        assert model.received == []

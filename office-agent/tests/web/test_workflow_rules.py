"""A workspace's deny and ask rules, PreToolUse hooks and the script policy hold for a saved
workflow's steps and for a workflow a conversation tests (decision 0103), through the server."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest
from langchain_core.messages import AIMessage

from coscribe.conversation import WorkspaceFolders
from coscribe.runtime_lg import AuditLog

from ..test_approved_pdf import _plan
from ..test_pdf_edit import _pdf
from .helpers import (
    FakeToolCallingChatModel,
    _client_lg,
    _receive_until,
    _stub_script_env,
    _tool_call,
    _wait_until,
)

WRITE = {"path": "kept/new.txt", "content": "X"}
SCRIPT = "open('kept/new.txt', 'w').write('X'); print(1)"
TOOL_STEP = {"id": "s", "kind": "tool", "title": "S", "tool": "Write", "args": WRITE}
CODE_STEP = {"id": "s", "kind": "script", "title": "S", "code": SCRIPT}
PYTHON_STEP = {**TOOL_STEP, "tool": "RunPython", "args": {"script": SCRIPT, "description": "w"}}
AGENT_STEP = {"id": "s", "kind": "agent", "title": "S", "goal": "do it", "tools": ["Write"]}


class Place:
    def __init__(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *says: AIMessage) -> None:
        self.workspace, self.state = tmp_path / "workspace", tmp_path / "state"
        (self.workspace / "kept").mkdir(parents=True)
        self.made = self.workspace / "kept" / "new.txt"
        _stub_script_env(monkeypatch)
        self.model = FakeToolCallingChatModel(responses=list(says))
        # "Never ask" and Bypass mode, so only the person's own rules are left to hold a call.
        self.open = lambda **settings: _client_lg(
            tmp_path, monkeypatch, self.model, allow_bypass_mode=True, **settings
        )

    def rules(self, **lists: list[str]) -> None:
        (self.workspace / ".coscribe").mkdir(exist_ok=True)
        path = self.workspace / ".coscribe" / "settings.json"
        path.write_text(json.dumps({"permissions": lists}), encoding="utf-8")
        WorkspaceFolders(self.state).accept(self.workspace)

    def audited(self) -> list[tuple[str, str, str]]:
        return [(e.tool_name, e.decision, e.reason) for e in AuditLog(self.state).read_all()]


def _save(client: Any, step: dict[str, Any]) -> str:
    body = {"name": "T", "kind": "manual", "at": "", "prompt": "", "approval_mode": "skip",
            "workflow": {"version": 2, "steps": [step]}}  # fmt: skip
    return str(client.post("/api/scheduled-tasks", json=body).json()["trigger_id"])


def _settled(client: Any, task: str, run_id: str) -> dict[str, Any]:
    def run() -> dict[str, Any]:
        tasks = client.get("/api/scheduled-tasks").json()
        runs = next(t for t in tasks if t["trigger_id"] == task)["runs"]
        return dict(next(r for r in runs if r["run_id"] == run_id))

    _wait_until(lambda: run()["status"] != "running")
    return run()


def _run(client: Any, step: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    task = _save(client, step)
    run_id = client.post(f"/api/scheduled-tasks/{task}/run", json={}).json()["run"]["run_id"]
    return task, _settled(client, task, run_id)


def _agent_writes() -> tuple[AIMessage, AIMessage]:
    return (
        AIMessage(content="", tool_calls=[_tool_call("c1", "Write", WRITE)]),
        AIMessage(content="It was refused."),
    )


@pytest.mark.parametrize(
    "step, rule",
    [
        (TOOL_STEP, "Write(kept/**)"),
        (PYTHON_STEP, "RunPython"),
        (CODE_STEP, "RunPython"),
        (AGENT_STEP, "Write(kept/**)"),
    ],
)
def test_a_workspace_deny_rule_holds_for_every_kind_of_step(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, step: dict[str, Any], rule: str
) -> None:
    place = Place(tmp_path, monkeypatch, *_agent_writes())
    place.rules(deny=[rule])
    with place.open() as client:
        _task, run = _run(client, step)

    assert not place.made.exists()
    if step is not AGENT_STEP:
        assert run["status"] == "failed" and f"deny this ({rule})" in run["error"]
    tool = "Write" if "Write" in rule else "RunPython"
    assert place.audited() == [(tool, "reject", "workspace_settings")]


@pytest.mark.parametrize("step", [TOOL_STEP, AGENT_STEP])
@pytest.mark.parametrize("approved", [True, False])
def test_a_workspace_ask_rule_waits_for_the_answer_on_the_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, step: dict[str, Any], approved: bool
) -> None:
    place = Place(tmp_path, monkeypatch, *_agent_writes())
    place.rules(ask=["Write(kept/**)"])
    with place.open() as client:
        task, run = _run(client, step)
        assert run["status"] == "needs_approval" and not place.made.exists()
        waiting = run["steps"][-1]
        assert waiting["output"] == "The workspace's settings ask for this (Write(kept/**))."
        assert waiting["agent"]["pending"] == {"tool": "Write", "args": WRITE}

        url = f"/api/scheduled-tasks/{task}/runs/{run['run_id']}/answer"
        assert client.post(url, json={"approved": approved}).status_code == 200
        done = _settled(client, task, run["run_id"])

    assert place.made.exists() is approved
    assert done["status"] == ("completed" if approved or step is AGENT_STEP else "failed")
    assert place.audited() == [("Write", "approve" if approved else "reject", "human")]


@pytest.mark.parametrize("step", [TOOL_STEP, CODE_STEP, AGENT_STEP])
def test_a_hook_can_refuse_every_kind_of_step(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, step: dict[str, Any]
) -> None:
    place = Place(tmp_path, monkeypatch, *_agent_writes())
    hook = tmp_path / "hook.py"
    hook.write_text("import sys; sys.stderr.write('not here'); sys.exit(2)", encoding="utf-8")
    config = tmp_path / "hooks.json"
    command = f'"{sys.executable}" "{hook}"'
    config.write_text(json.dumps({"PreToolUse": [command]}), encoding="utf-8")
    with place.open(hooks_config_path=config) as client:
        _task, run = _run(client, step)

    assert not place.made.exists()
    assert [entry[1:] for entry in place.audited()] == [("reject", "hook_veto")]
    if step is not AGENT_STEP:
        assert run["status"] == "failed" and "not here" in run["error"]


@pytest.mark.parametrize("step", [PYTHON_STEP, CODE_STEP])
def test_the_script_policy_forbids_a_step_as_it_forbids_a_call(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, step: dict[str, Any]
) -> None:
    place = Place(tmp_path, monkeypatch)
    policy = tmp_path / "policy.json"
    rule = {"pattern": "kept", "decision": "forbidden", "justification": "kept stays as it is"}
    policy.write_text(json.dumps({"rules": [rule]}), encoding="utf-8")
    with place.open(exec_policy_path=policy) as client:
        _task, run = _run(client, step)

    assert run["status"] == "failed" and "kept stays as it is" in run["error"]
    assert not place.made.exists()
    assert place.audited() == [("RunPython", "reject", "exec_policy")]


@pytest.mark.parametrize("verdict, status", [("deny", "failed"), ("ask", "stopped_at_approval")])
def test_testing_a_workflow_in_a_conversation_meets_the_rules(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, verdict: str, status: str
) -> None:
    place = Place(tmp_path, monkeypatch)
    place.rules(**{verdict: ["Write(kept/**)"]})
    with place.open() as client:
        task = _save(client, TOOL_STEP)
        call = _tool_call("c1", "TestWorkflow", {"task_id": task})
        place.model.responses = [AIMessage(content="", tool_calls=[call]), AIMessage(content="ok")]
        with client.websocket_connect("/ws/t1") as ws:
            _receive_until(ws, "history")
            ws.send_json({"type": "user_message", "text": "/bypass"})
            _receive_until(ws, "state")
            ws.send_json({"type": "user_message", "text": "test it"})
            tested = _receive_until(ws, "tool_result")[-1]["result"]
            _receive_until(ws, "tasks_changed")

    assert tested["status"] == status and not place.made.exists()
    held = tested["steps"][0]
    assert "The workspace's settings" in (held["error"] or held["output"])


def test_a_rule_holds_for_a_step_while_a_skill_waits_for_the_person(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Decision 0107."""
    place = Place(tmp_path, monkeypatch)
    place.rules(deny=["Write(kept/**)"])
    skill = place.workspace / ".coscribe" / "skills" / "new" / "SKILL.md"
    skill.parent.mkdir(parents=True)
    skill.write_text("---\nname: New\ndescription: d\n---\nText\n", encoding="utf-8")
    with place.open() as client:
        _task, run = _run(client, TOOL_STEP)

    assert run["status"] == "failed" and "deny this (Write(kept/**))" in run["error"]
    assert not place.made.exists()


@pytest.mark.parametrize("held", ["deny", "ask"])
def test_a_rule_stops_an_insertion_the_person_approved(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, held: str
) -> None:
    place = Place(tmp_path, monkeypatch)
    book = place.workspace / "book.pdf"
    _pdf(book, ["cover", "end"])
    _pdf(place.workspace / "new.pdf", ["signed"])
    before = book.read_bytes()
    with place.open() as client:
        body = {"name": "Insert", "kind": "manual", "at": "", "workflow": _plan()}
        task = client.post("/api/scheduled-tasks", json=body).json()["trigger_id"]
        started = client.post(f"/api/scheduled-tasks/{task}/run", json={}).json()["run"]["run_id"]
        waiting = _settled(client, task, started)
        assert waiting["status"] == "needs_approval"
        place.rules(**{held: ["EditPdf(book.pdf)"]})
        yes = {"approved": True, "pause_id": waiting["pdf_approval"]["pause_id"]}
        client.post(f"/api/scheduled-tasks/{task}/runs/{started}/answer", json=yes)
        run = _settled(client, task, started)
    assert run["status"] == "failed" and "EditPdf(book.pdf)" in run["error"]
    assert book.read_bytes() == before

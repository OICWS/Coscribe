from __future__ import annotations

import asyncio
import json
import os
from collections.abc import AsyncIterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from coscribe.tools import BROWSER_HOST
from coscribe.workflow_spec import parse_workflow
from coscribe.workflows.engine import StepContext, StepRecord
from coscribe.workflows.testing import run_test, uses_browser


def _ctx(tmp_path: Path, tools: dict[str, Any]) -> StepContext:
    return StepContext(
        tools=tools,
        workspace_root=tmp_path,
        state_dir=tmp_path / "state",
        make_model=lambda name: None,
    )


def _read(step_id: str, path: str) -> dict[str, Any]:
    return {
        "id": step_id,
        "kind": "tool",
        "title": f"Read {path}",
        "tool": "Read",
        "args": {"path": path},
        "save_as": step_id,
    }


def _read_file(path: str) -> str:
    if path == "missing.txt":
        raise FileNotFoundError(f"No such file: {path}")
    return f"text of {path}" * 100


async def test_a_failed_test_names_the_step_and_lists_the_unreached(tmp_path: Path) -> None:
    workflow = parse_workflow(
        {"steps": [_read("a", "a.txt"), _read("b", "missing.txt"), _read("c", "c.txt")]}
    )
    seen: list[tuple[str, str]] = []

    async def on_step(record: StepRecord) -> None:
        seen.append((record.step_id, record.status))

    result = await run_test(workflow, _ctx(tmp_path, {"Read": _read_file}), None, on_step)

    assert result["status"] == "failed"
    assert result["failed_step"] == "b" and "missing.txt" in result["error"]
    assert [s["status"] for s in result["steps"]] == ["done", "failed", "not reached"]
    assert result["steps"][0]["output"].endswith("…") and len(result["steps"][0]["output"]) == 401
    assert seen == [("a", "running"), ("a", "done"), ("b", "running"), ("b", "failed")]


async def test_a_test_stops_before_an_approval(tmp_path: Path) -> None:
    approve = {"id": "ok", "kind": "approval", "title": "OK?", "message": "Send it?"}
    workflow = parse_workflow({"steps": [_read("a", "a.txt"), approve, _read("c", "c.txt")]})

    result = await run_test(workflow, _ctx(tmp_path, {"Read": _read_file}))

    assert result["status"] == "stopped_at_approval"
    assert result["failed_step"] is None and result["error"] is None
    assert [s["status"] for s in result["steps"]] == ["done", "waiting", "not reached"]


def _send(step_id: str) -> dict[str, Any]:
    return {"id": step_id, "kind": "tool", "title": "Submit the claim", "tool": "send",
            "args": {"to": "{{row}}"}, "irreversible": True}  # fmt: skip


async def test_a_test_stops_before_a_step_that_cant_be_taken_back(tmp_path: Path) -> None:
    sent: list[str] = []
    loop = {"id": "each", "kind": "loop", "title": "Each row", "over": "rows", "item": "row",
            "steps": [_send("submit")]}  # fmt: skip
    rows = {"id": "rows", "kind": "tool", "title": "Read the rows", "tool": "rows",
            "save_as": "rows"}  # fmt: skip
    workflow = parse_workflow({"steps": [rows, loop]})
    tools = {"rows": lambda: ["a", "b"], "send": lambda to: sent.append(to)}

    result = await run_test(workflow, _ctx(tmp_path, tools))

    assert result["status"] == "stopped_before_irreversible"
    assert result["stopped_before"] == {"id": "submit", "title": "Submit the claim"}
    assert [s["id"] for s in result["steps"]] == ["rows", "each", "submit"]
    assert result["steps"][2]["status"] == "not reached"
    assert sent == []

    for_real = await run_test(workflow, _ctx(tmp_path, tools), send_for_real=True)

    assert for_real["status"] == "passed"
    assert sent == ["a", "b"]
    passes = [r for r in for_real["records"] if r["step_id"] == "submit"]
    assert [r["iteration"] for r in passes] == [[0], [1]]
    assert all(r["status"] == "done" for r in passes)


async def test_a_workflow_that_cant_run_fails_the_test(tmp_path: Path) -> None:
    workflow = parse_workflow({"steps": [_read("a", "a.txt")]})

    result = await run_test(workflow, _ctx(tmp_path, {}))

    assert result["status"] == "failed" and "Read" in result["error"]


async def test_a_test_lists_the_files_it_wrote_with_their_shape(tmp_path: Path) -> None:
    (tmp_path / "old.csv").write_text("a,b\n", encoding="utf-8")
    os.utime(tmp_path / "old.csv", (1, 1))

    def write_file(path: str, content: str) -> dict[str, Any]:
        (tmp_path / path).write_bytes(content.encode("utf-8"))
        return {"path": path, "note": {"files": ["old.csv", "missing.csv"]}}

    step = {
        "id": "w",
        "kind": "tool",
        "title": "Write",
        "tool": "Write",
        "args": {"path": "out.csv", "content": "name,amount\nA,1\nB,2\n"},
    }
    result = await run_test(
        parse_workflow({"steps": [step]}), _ctx(tmp_path, {"Write": write_file})
    )

    assert result["status"] == "passed"
    assert result["files"] == [{"path": "out.csv", "size": 20, "rows": 3, "columns": 2}]


def test_uses_browser_looks_inside_nested_steps() -> None:
    click = {
        "id": "click",
        "kind": "tool",
        "title": "Click",
        "tool": "Click",
        "args": {"ref": 'button "Go"'},
    }
    loop = {
        "id": "each",
        "kind": "loop",
        "title": "Each",
        "over": "a",
        "item": "x",
        "steps": [click],
    }

    assert uses_browser(parse_workflow({"steps": [_read("a", "a.txt"), loop]}))
    assert not uses_browser(parse_workflow({"steps": [_read("a", "a.txt")]}))


def test_browser_runs_lock_per_thread() -> None:
    from coscribe.tools import browser_run

    assert browser_run("a") is browser_run("a")
    assert browser_run("a") is not browser_run("b")


@pytest.fixture
async def browser_commands() -> AsyncIterator[list[dict[str, Any]]]:
    queue = BROWSER_HOST.attach()
    commands = []

    async def desktop() -> None:
        while True:
            command = await queue.get()
            commands.append(command)
            if command["id"]:
                BROWSER_HOST.resolve(command["id"], {"ok": True, "result": {}})

    responder = asyncio.create_task(desktop())
    try:
        yield commands
    finally:
        responder.cancel()
        await asyncio.gather(responder, return_exceptions=True)
        BROWSER_HOST.detach(queue)


async def test_workflow_test_uses_the_task_or_draft_viewport_until_the_last_picture(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, browser_commands: list[dict[str, Any]],
) -> None:
    from langchain_core.messages import ToolMessage

    from coscribe.conversation.workflow_drafting import WorkflowDrafting
    from coscribe.tools import ScheduledTriggerStore, create_trigger

    thread = "chat"
    host = SimpleNamespace(
        thread_id=thread, settings=SimpleNamespace(state_dir=tmp_path),
        _live_websocket=None, _turn_websocket=None,
    )
    drafting = WorkflowDrafting(host)

    def read_page() -> str:
        BROWSER_HOST.call("snapshot", {}, thread, 3)
        return "Report"

    ctx = _ctx(tmp_path, {"ReadPage": read_page})
    monkeypatch.setattr(drafting, "workflow_context", lambda model: ctx)
    tool = drafting._build_test_workflow_tool()
    workflow = {"steps": [{"id": "read", "title": "Report", "kind": "tool",
                           "tool": "ReadPage", "args": {}}]}
    saved = {"width": 1440, "height": 900}
    proposed = {"width": 1280, "height": 720}
    task = create_trigger(
        ScheduledTriggerStore(tmp_path), name="Report", kind="daily", at="09:00",
        prompt="", workflow=workflow, browser_viewport=saved,
    )
    draft = {"draft_id": "d1", "workflow": workflow, "browser_viewport": proposed}
    revision = {**draft, "trigger_id": task.trigger_id}
    no_proposal = {"draft_id": "d1", "workflow": workflow}
    cases = [
        ({"task_id": task.trigger_id}, draft, saved),
        ({"draft_id": "d1"}, draft, proposed),
        ({"draft_id": "d1"}, revision, saved),
        ({"draft_id": "d1"}, no_proposal, {"width": 1280, "height": 768}),
    ]
    commands = browser_commands
    for source, data, size in cases:
        message = ToolMessage(content=json.dumps(data), name="DraftWorkflow", tool_call_id="d")
        commands.clear()
        result = await tool.coroutine(state={"messages": [message]}, tool_call_id="t", **source)
        assert json.loads(result)["status"] == "passed", result
        await BROWSER_HOST.request("snapshot", {}, thread, 3)
        steps = [c for c in commands if c["id"]]
        assert [c["action"] for c in steps] == ["snapshot", "screenshot", "snapshot"]
        assert [c.get("browser_viewport") for c in steps] == [size, size, None]
        assert commands[-2]["action"] == "release_viewport"
        assert all("saved_workflow" not in c["args"] for c in commands)


@pytest.mark.parametrize(
    "route", ["agent_then_tool", "bounded", "delegated", "called", "no_page", "legacy"]
)
async def test_workflow_agent_keeps_the_proposed_size_only_for_its_own_page(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, browser_commands: list[dict[str, Any]],
    route: str,
) -> None:
    from langchain_core.messages import ToolMessage

    from coscribe.conversation.workflow_drafting import WorkflowDrafting
    from coscribe.runtime import tool_metadata
    from coscribe.tools import ScheduledTriggerStore, create_trigger
    from coscribe.workflows import TaskSource
    from tests.test_workflow_agent_runner import Env, _agent, _calls, _says, _spawn

    thread = "run-thread"
    size = {"width": 1440, "height": 900}
    answers = [_calls(("ReadPage", {})), _says("Report")]
    if route == "delegated":
        answers = [_spawn("Read the page"), *answers, _says("Finished")]
    elif route == "no_page":
        answers = [_says("No page needed")]
    env = Env(tmp_path, answers)

    def read_page() -> str:
        """Read the current report."""
        BROWSER_HOST.call("snapshot", {}, thread, 3)
        return "Report"

    env.tools = [
        tool_metadata(read_page, name="ReadPage", risk_category="READ", category="browser")
    ]
    ctx = _ctx(tmp_path, {"ReadPage": read_page})
    ctx.run_agent = env.runner()
    host = SimpleNamespace(
        thread_id=thread, settings=SimpleNamespace(state_dir=tmp_path),
        _live_websocket=None, _turn_websocket=None,
    )
    drafting = WorkflowDrafting(host)
    monkeypatch.setattr(drafting, "workflow_context", lambda model: ctx)
    steps = [_agent(tools=["ReadPage"]) if route == "bounded" else _agent(autonomy="high")]
    if route == "agent_then_tool":
        steps.append(
            {"id": "check", "title": "Check", "kind": "tool", "tool": "ReadPage", "args": {}}
        )
    if route == "called":
        # The caller owns the tab. A called task uses its own size only on a separate run.
        store = ScheduledTriggerStore(tmp_path)
        ctx.tasks = TaskSource(store)
        task = create_trigger(
            store, name="Child", kind="manual", at="", prompt="",
            workflow={"version": 2, "steps": steps},
            browser_viewport={"width": 1280, "height": 720},
        )
        steps = [{"id": "call", "kind": "run_task", "title": "Call", "task": task.trigger_id}]
    draft = {"draft_id": "d1", "workflow": {"version": 2, "steps": steps}, "browser_viewport": size}
    if route == "legacy":
        # A revision's suggestion must not silently enable a fixed layout for an older task.
        original = create_trigger(
            ScheduledTriggerStore(tmp_path), name="Original", kind="manual", at="", prompt="",
            workflow=draft["workflow"], browser_viewport=None,
        )
        draft["trigger_id"] = original.trigger_id
    message = ToolMessage(content=json.dumps(draft), name="DraftWorkflow", tool_call_id="d")
    tool = drafting._build_test_workflow_tool()
    result = await tool.coroutine(state={"messages": [message]}, tool_call_id="t", draft_id="d1")
    assert json.loads(result)["status"] == "passed", result
    # A normal chat request also drains the preceding fire-and-forget controls.
    await BROWSER_HOST.request("snapshot", {}, thread, 3)
    assert "browser_viewport" not in browser_commands[-1]
    commands = browser_commands[:-1]
    if route == "no_page":
        assert not commands
        return
    if route == "legacy":
        assert [c["action"] for c in commands] == ["snapshot"]
        assert "browser_viewport" not in commands[0]
        return
    reads = [c for c in commands if c["action"] == "snapshot"]
    assert len(reads) == (2 if route == "agent_then_tool" else 1), commands
    assert all(c.get("browser_viewport") == size for c in reads), reads
    assert all("saved_workflow" not in c["args"] for c in reads)
    assert commands[-1]["action"] == "release_viewport"
    if route != "agent_then_tool":
        assert [c["action"] for c in commands] == ["snapshot", "release_viewport"]


def test_workflow_context_only_passes_layout_to_the_same_thread() -> None:
    from contextvars import ContextVar

    from coscribe.browser_viewport import DEFAULT_VIEWPORT, TEST_VIEWPORT, WorkflowTestViewport
    from coscribe.tools import WorkspaceScope

    unrelated = ContextVar("unrelated", default=False)
    marker = unrelated.set(True)
    viewport = WorkflowTestViewport("chat", DEFAULT_VIEWPORT)
    token = TEST_VIEWPORT.set(viewport)
    try:
        child = WorkspaceScope.workflow_context("chat")
        assert child.run(TEST_VIEWPORT.get) is viewport
        assert not child.run(unrelated.get)
        assert WorkspaceScope.workflow_context("other").run(TEST_VIEWPORT.get) is None
        assert child.run(WorkspaceScope.workflow_context).run(TEST_VIEWPORT.get) is viewport
    finally:
        TEST_VIEWPORT.reset(token)
        unrelated.reset(marker)

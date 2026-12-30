import sys
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("langgraph", reason="needs the langgraph_spike extra installed")

from langgraph.checkpoint.memory import InMemorySaver

from coscribe.needs_permission import NeedsPermission
from coscribe.workflow_spec import AgentStep, parse_workflow
from coscribe.workflows.engine import StepContext, StepRecord, WorkflowRun
from coscribe.workflows.permissions import (
    granted_by,
    outside_declared,
    site_of,
    summarize,
    untrusted_agent_steps,
)


def _workflow(steps: list[dict[str, Any]], inputs: list[dict[str, Any]] | None = None) -> Any:
    return parse_workflow({"inputs": inputs or [], "steps": steps})


def test_site_of_names_a_site_as_the_desktop_app_does() -> None:
    assert site_of("https://www.Example.com/a?b=1") == "example.com"
    assert site_of("sap.corp.local:8443/ui") == "sap.corp.local"
    assert site_of("") is None


def test_granted_by_lists_the_sites_and_folders_the_steps_name() -> None:
    workflow = _workflow(
        [
            {"id": "a", "title": "Open", "kind": "tool", "tool": "OpenPage",
             "args": {"url": "https://www.sap.example.com/start"}},
            {"id": "b", "title": "Wait", "kind": "tool", "tool": "WaitForPage",
             "args": {"download": True, "save_to": "D:\\reports\\monthly"}},
            {"id": "c", "title": "Write", "kind": "tool", "tool": "Write",
             "args": {"path": "/srv/out/result.txt", "content": "x"}},
            {"id": "d", "title": "Inside", "kind": "tool", "tool": "Write",
             "args": {"path": "notes.txt", "content": "x"}},
        ]
    )
    named = granted_by(workflow)
    assert named["sites"] == ["sap.example.com"]
    # A drive-less path is not absolute on Windows, so only POSIX sees /srv/out.
    expected = ["D:\\reports\\monthly"] + ([] if sys.platform == "win32" else ["/srv/out"])
    assert named["folders"] == expected


def test_a_site_from_an_input_counts_through_its_default_or_is_left_for_run_time() -> None:
    steps = [
        {"id": "a", "title": "Open", "kind": "tool", "tool": "OpenPage",
         "args": {"url": "{{site}}"}}
    ]
    with_default = _workflow(steps, [{"name": "site", "default": "https://erp.example.com"}])
    assert granted_by(with_default)["sites"] == ["erp.example.com"]
    without = _workflow(steps, [{"name": "site"}])
    assert granted_by(without)["sites"] == []
    assert summarize(without, {})["sites_at_run_time"] == ["Open"]


def test_summarize_lists_scripts_and_consequential_tools_but_not_browser_steps() -> None:
    workflow = _workflow(
        [
            {"id": "a", "title": "Crunch", "kind": "script", "code": "print('{}')"},
            {"id": "b", "title": "Tell the team", "kind": "tool", "tool": "slack_post_message",
             "args": {"text": "hi"}},
            {"id": "c", "title": "Open", "kind": "tool", "tool": "OpenPage",
             "args": {"url": "example.com"}},
            {"id": "d", "title": "Read", "kind": "tool", "tool": "Read",
             "args": {"path": "a.txt"}},
        ]
    )
    summary = summarize(
        workflow,
        {"slack_post_message": "EXTERNAL", "OpenPage": "EXTERNAL", "Read": "READ"},
        {"folders": ["D:\\extra"], "sites": []},
    )
    assert summary["scripts"] == ["Crunch"]
    assert summary["notable"] == [
        {"tool": "slack_post_message", "title": "Tell the team", "risk": "EXTERNAL"}
    ]
    assert summary["folders"] == ["D:\\extra"]
    assert summary["sites"] == ["example.com"]


class _Harness:
    """A workflow with one tool step that needs a folder until allowed."""

    def __init__(self, tmp_path: Path) -> None:
        self.allowed = False
        self.calls = 0
        self.records: list[StepRecord] = []
        self.workflow = _workflow(
            [
                {"id": "save", "title": "Save the report", "kind": "tool", "tool": "save",
                 "args": {}, "save_as": "saved"},
            ]
        )

        def save() -> str:
            self.calls += 1
            if not self.allowed:
                raise NeedsPermission("folder", "D:\\reports", "D:\\reports isn't allowed.")
            return "saved"

        self.ctx = StepContext(
            tools={"save": save},
            workspace_root=tmp_path,
            state_dir=tmp_path,
            make_model=lambda _model: None,
            ask_permission=True,
        )

    async def on_step(self, record: StepRecord) -> None:
        self.records.append(record)

    def run(self) -> WorkflowRun:
        return WorkflowRun(self.workflow, self.ctx, InMemorySaver(), "t1", self.on_step)


async def test_a_step_that_needs_a_folder_waits_then_carries_on_once_allowed(
    tmp_path: Path,
) -> None:
    harness = _Harness(tmp_path)
    run = harness.run()

    outcome = await run.start({})
    assert outcome.status == "waiting"
    assert outcome.step_id == "save"
    assert outcome.request is not None
    assert outcome.request["permission"] == {
        "kind": "folder",
        "target": "D:\\reports",
        "message": "D:\\reports isn't allowed.",
    }
    waiting = [r for r in harness.records if r.status == "waiting"]
    assert waiting and waiting[-1].permission is not None

    harness.allowed = True
    outcome = await run.answer(True)
    assert outcome.status == "completed"
    assert outcome.values["saved"] == "saved"


async def test_a_browser_step_on_a_sign_in_form_waits_for_the_person_not_a_heal(
    tmp_path: Path,
) -> None:
    from coscribe.tools.web.browser import BrowserHost, build_browser_tools

    class _Host(BrowserHost):
        signed_in = False

        def call(
            self, action: str, args: dict[str, Any], thread_id: str, timeout: float = 30
        ) -> dict[str, Any]:
            if not self.signed_in:
                raise NeedsPermission("sign_in", "erp.example", "erp.example asks you to sign in.")
            return {"element": 'button "Export"'}

    async def no_heal(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("a sign-in is the person's, not an agent's")

    host = _Host()
    tools = {t.__name__: t for t in build_browser_tools("run-1", host, saved_workflow=True)}
    records: list[StepRecord] = []
    workflow = parse_workflow(
        {"autonomy": "self_healing", "steps": [
            {"id": "export", "kind": "tool", "title": "Export", "tool": "Click",
             "args": {"ref": 'button "Export"'}}]}
    )  # fmt: skip
    ctx = StepContext(
        tools=tools,
        workspace_root=tmp_path,
        state_dir=tmp_path,
        make_model=lambda _model: None,
        ask_permission=True,
        run_agent=no_heal,
    )
    run = WorkflowRun(workflow, ctx, InMemorySaver(), "t1", records.append)

    outcome = await run.start({})
    assert outcome.status == "waiting"
    assert outcome.request is not None and outcome.request["permission"]["kind"] == "sign_in"

    host.signed_in = True
    outcome = await run.answer(True)
    assert outcome.status == "completed"


async def test_a_step_stopped_at_a_site_after_it_acted_is_not_run_again(tmp_path: Path) -> None:
    clicks: list[str] = []

    def click(ref: str) -> str:
        clicks.append(ref)
        raise NeedsPermission("site", "pay.example", "It stopped at pay.example.", acted=True)

    async def no_heal(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("a site the person hasn't allowed is not an agent's to get past")

    workflow = parse_workflow(
        {"autonomy": "self_healing", "steps": [
            {"id": "send", "kind": "tool", "title": "Send", "tool": "Click",
             "args": {"ref": 'button "Send"'},
             "on_failure": {"retries": 2, "wait_seconds": 0}}]}
    )  # fmt: skip
    ctx = StepContext(
        tools={"Click": click},
        workspace_root=tmp_path,
        state_dir=tmp_path,
        make_model=lambda _model: None,
        ask_permission=True,
        run_agent=no_heal,
    )

    outcome = await WorkflowRun(workflow, ctx, InMemorySaver(), "t4", lambda _r: None).start({})

    assert (outcome.status, outcome.error) == ("failed", "It stopped at pay.example.")
    assert clicks == ['button "Send"']


async def test_declining_a_permission_fails_the_step(tmp_path: Path) -> None:
    harness = _Harness(tmp_path)
    run = harness.run()
    await run.start({})

    outcome = await run.answer(False)
    assert outcome.status == "failed"
    assert outcome.error is not None and outcome.error.startswith("Not allowed")


async def test_without_permission_to_ask_the_step_just_fails_with_what_to_allow(
    tmp_path: Path,
) -> None:
    harness = _Harness(tmp_path)
    harness.ctx.ask_permission = False

    outcome = await harness.run().start({})

    assert outcome.status == "failed"
    assert outcome.error == "D:\\reports isn't allowed."


async def test_a_script_step_the_guard_stopped_needs_the_folder(tmp_path: Path) -> None:
    workflow = _workflow(
        [{"id": "s", "title": "Write it", "kind": "script", "code": "print('{}')"}]
    )

    def blocked(workspace: Path, state: Path, script: str, timeout: float) -> dict[str, object]:
        return {
            "exit_code": 1,
            "stdout": "",
            "stderr": "",
            "timed_out": False,
            "blocked_write": "D:\\reports\\a.xlsx",
            "blocked_folder": "D:\\reports",
        }

    ctx = StepContext(
        tools={},
        workspace_root=tmp_path,
        state_dir=tmp_path,
        make_model=lambda _model: None,
        run_script=blocked,
        ask_permission=True,
    )
    outcome = await WorkflowRun(workflow, ctx, InMemorySaver(), "t2", lambda _r: None).start({})

    assert outcome.status == "waiting"
    assert outcome.request is not None
    assert outcome.request["permission"]["target"] == "D:\\reports"


async def test_a_blocked_write_with_no_folder_to_offer_fails_rather_than_ask_for_a_drive(
    tmp_path: Path,
) -> None:
    workflow = _workflow(
        [{"id": "s", "title": "Write it", "kind": "script", "code": "print('{}')"}]
    )

    def blocked(workspace: Path, state: Path, script: str, timeout: float) -> dict[str, object]:
        return {
            "exit_code": 1,
            "stdout": "",
            "stderr": "",
            "timed_out": False,
            "blocked_write": "C:\\",
            "blocked_folder": None,
        }

    ctx = StepContext(
        tools={},
        workspace_root=tmp_path,
        state_dir=tmp_path,
        make_model=lambda _model: None,
        run_script=blocked,
        ask_permission=True,
    )
    outcome = await WorkflowRun(workflow, ctx, InMemorySaver(), "t3", lambda _r: None).start({})

    assert outcome.status == "failed"
    assert outcome.error is not None and "Settings > Allowed folders" in outcome.error


def test_a_path_outside_the_scope_asks_for_its_nearest_folder(tmp_path: Path) -> None:
    from coscribe.tools._workspace import WorkspaceScope

    (tmp_path / "elsewhere").mkdir()
    scope = WorkspaceScope(tmp_path / "workspace")

    with pytest.raises(NeedsPermission) as raised:
        scope.resolve(str(tmp_path / "elsewhere" / "new" / "a.txt"), write=True)

    assert raised.value.kind == "folder"
    assert raised.value.target == str(tmp_path / "elsewhere")
    assert "outside any allowed directory" in str(raised.value)


@pytest.mark.parametrize(
    ("acted", "reason", "said"),
    [
        (False, "", "Allow it for the workflow"),
        (True, "", "stays done. Allow it for the workflow"),
        (True, " It isn't used in the browser.", "stays done. It isn't used in the browser."),
    ],
)
def test_the_browser_host_turns_the_desktop_apps_site_refusal_into_a_permission_ask(
    acted: bool, reason: str, said: str
) -> None:
    import asyncio

    from coscribe.needs_permission import SITE_MARK, STOPPED_AT_SITE_MARK
    from coscribe.tools.web.browser import BrowserHost

    host = BrowserHost()
    mark = STOPPED_AT_SITE_MARK if acted else SITE_MARK

    async def scenario() -> NeedsPermission:
        outbox = host.attach()

        async def desktop() -> None:
            sent = await outbox.get()
            host.resolve(sent["id"], {"ok": False, "error": f"{mark}evil.example.com{reason}"})

        asyncio.create_task(desktop())
        try:
            await host.request("navigate", {"url": "evil.example.com"}, "t", 5)
        except NeedsPermission as exc:
            return exc
        raise AssertionError("no refusal")

    asked = asyncio.run(scenario())
    assert (asked.kind, asked.target, asked.acted) == ("site", "evil.example.com", acted)
    assert said in asked.message


def test_sites_in_reads_the_hosts_a_runs_outputs_show() -> None:
    from coscribe.workflows.permissions import sites_in

    outputs = [
        "Tab 1: Start -- https://www.sap.example.com/start?x=1",
        {"tab": {"url": "https://erp.example.com/a"}},
        "Tab 1: Start -- https://sap.example.com/again",
    ]
    assert sites_in(outputs) == ["sap.example.com", "erp.example.com"]


def test_a_task_keeps_what_its_runs_were_allowed(tmp_path: Path) -> None:
    from coscribe.tools.bookkeeping.scheduled_tasks import ScheduledTriggerStore, create_trigger

    store = ScheduledTriggerStore(tmp_path)
    created = create_trigger(
        store,
        name="Report",
        kind="manual",
        at="",
        prompt="",
        workflow={"steps": [{"id": "a", "title": "Wait", "kind": "check", "conditions": [
            {"left": {"value": 1}, "op": "eq", "right": {"value": 1}}]}]},
    )
    store.grant(created.trigger_id, "folders", "D:\\reports")
    store.grant(created.trigger_id, "folders", "D:\\reports")
    store.grant(created.trigger_id, "sites", "sap.example.com")

    loaded = store.load(created.trigger_id)
    assert loaded is not None
    assert loaded.permissions == {"folders": ["D:\\reports"], "sites": ["sap.example.com"]}


def _v2(steps: list[dict[str, Any]], inputs: list[dict[str, Any]] | None = None) -> Any:
    return parse_workflow({"version": 2, "inputs": inputs or [], "steps": steps})


def _agent_step(step_id: str, goal: str, **extra: Any) -> dict[str, Any]:
    return {"id": step_id, "kind": "agent", "title": step_id.title(), "goal": goal,
            "tools": ["Read"], **extra}  # fmt: skip


def test_an_agent_steps_declared_folders_and_sites_are_what_saving_allows() -> None:
    workflow = _v2(
        [_agent_step("a", "Sort", folders=["D:\\mail"], sites=["https://www.crm.example.com/x"])]
    )

    assert granted_by(workflow) == {"folders": ["D:\\mail"], "sites": ["crm.example.com"]}


@pytest.mark.parametrize(
    "tool, args, outside",
    [
        ("OpenPage", {"url": "https://other.test/a"}, True),
        ("WebFetch", {"url": "https://other.test/a"}, True),
        ("WebFetch", {"url": "https://docs.crm.test/a"}, False),
        ("DownloadImage", {"url": "https://other.test/a.png", "path": "a.png"}, True),
        ("DownloadImage", {"url": "https://crm.test/a.png", "path": "a.png"}, False),
        # A link written into a document opens no site.
        ("AddLink", {"url": "https://other.test/a", "path": "a.pptx"}, False),
        ("CopyFile", {"source": "/other/a.txt", "destination": "a.txt"}, True),
        ("MoveFile", {"source": "/other/a.txt", "destination": "a.txt"}, True),
        ("MoveFile", {"source": "/mail/a.txt", "destination": "a.txt"}, False),
        ("AddSlideImage", {"path": "a.pptx", "image_path": "/other/a.png"}, True),
        ("EditPdf", {"path": "a.pdf", "save_as": "/other/a.pdf"}, True),
        ("UploadFile", {"paths": ["a.txt", "/other/b.txt"]}, True),
        ("UploadFile", {"paths": ["a.txt", "/mail/b.txt"]}, False),
    ],
)
def test_a_bounded_steps_call_is_held_to_the_folders_and_sites_it_declares(
    tool: str, args: dict[str, Any], outside: bool
) -> None:
    step = AgentStep(**_agent_step("a", "Sort", folders=["/mail"], sites=["crm.test"]))

    assert outside_declared(step, tool, args, "/workspace") is outside


def test_an_agent_step_that_reads_outside_content_is_marked_read_only() -> None:
    workflow = _v2(
        [
            {"id": "page", "kind": "tool", "title": "Read the page", "tool": "ReadPage",
             "save_as": "page"},
            {"id": "gist", "kind": "llm", "title": "Gist", "prompt": "{{page}}",
             "fields": [{"name": "rows", "type": "list"}], "save_as": "gist"},
            {"id": "each", "kind": "loop", "title": "Each row", "over": "gist.rows",
             "steps": [_agent_step("act", "Handle {{item}}")]},
            _agent_step("clean", "Tidy the workspace"),
            _agent_step("browse", "Look around", tools=["ReadPage"], save_as="seen"),
            _agent_step("after", "Use {{seen.report}}"),
        ]
    )  # fmt: skip

    assert untrusted_agent_steps(workflow, {"ReadPage"}) == ["act", "after"]
    agents = summarize(workflow, {}, None, {"ReadPage"})["agents"]
    assert [(a["title"], a["read_only"]) for a in agents] == [
        ("Act", True), ("Clean", False), ("Browse", False), ("After", True),
    ]  # fmt: skip


@pytest.mark.parametrize("autonomy", ["high", "full"])
def test_what_an_agent_with_the_environments_tools_made_is_outside_content(autonomy: str) -> None:
    workflow = _v2(
        [
            {"id": "a", "kind": "agent", "autonomy": autonomy, "title": "Find",
             "goal": "Find today's prices on the web", "save_as": "prices"},
            _agent_step("b", "Write {{prices.report}}", tools=["Write"]),
        ]
    )  # fmt: skip

    assert untrusted_agent_steps(workflow, {"WebSearch"}) == ["b"]


def test_a_value_collected_from_outside_content_stays_outside_content() -> None:
    workflow = _v2(
        [
            {"id": "files", "kind": "tool", "title": "List", "tool": "Glob",
             "save_as": "files"},
            {"id": "each", "kind": "loop", "title": "Each", "over": "files",
             "collect": "body", "save_as": "bodies",
             "steps": [{"id": "fetch", "kind": "tool", "title": "Fetch", "tool": "HttpRequest",
                        "args": {"url": "{{item}}"}, "save_as": "body"}]},
            _agent_step("use", "Read {{bodies}}"),
        ]
    )  # fmt: skip

    assert untrusted_agent_steps(workflow, {"HttpRequest"}) == ["use"]
    assert untrusted_agent_steps(workflow, set()) == []

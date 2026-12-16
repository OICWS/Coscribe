"""Approval baseline for two runs of the same scheduled workflow (#1106)."""

from pathlib import Path

import pytest

from coscribe.workflows import WorkflowRun
from tests.test_workflow_agent_runner import Env, _agent, _calls, _says


async def test_each_run_asks_once_for_the_write_outside_the_step_tools(tmp_path: Path) -> None:
    script = [
        _calls(("Read", {"path": "in.txt"})),
        _calls(("Write", {"path": "out.txt", "content": "three urgent mails"})),
        _says("Wrote the summary."),
    ]
    env = Env(tmp_path, script * 2)
    first = env.run([_agent(tools=["Read"])], mode="manual")
    second = WorkflowRun(first.workflow, first.ctx, env.checkpointer, "run-2", env.records.append)
    counts = []
    reasons = []
    for run in (first, second):
        outcome = await run.start({})
        prompts = []
        while outcome.status == "waiting":
            assert outcome.request is not None
            prompts.append(outcome.request["pending"])
            outcome = await run.answer(True)
        assert outcome.status == "completed"
        counts.append(len(prompts))
        for prompt in prompts:
            assert prompt["tool"] == "Write"
            reasons.append(prompt.get("asked_because"))

    assert counts == [1, 1]
    assert env.ran == ["read in.txt", "write out.txt"] * 2
    assert reasons == ["workflow_tool"] * 2
    human = [entry for entry in env.audit() if entry["reason"] == "human"]
    assert [entry["asked_because"] for entry in human] == ["workflow_tool"] * 2


async def test_replay_preserves_each_prompt_reason_in_a_mixed_batch(tmp_path: Path) -> None:
    env = Env(
        tmp_path,
        [
            _calls(
                ("Write", {"path": "out.txt", "content": "summary"}),
                ("Read", {"path": "../other/in.txt"}),
            ),
            _says("Done."),
        ],
    )
    run = env.run([_agent(tools=["Read"])])
    expected = ["workflow_tool", "workflow_scope"]
    outcome = await run.start({})
    for reason in expected:
        assert outcome.status == "waiting" and outcome.request is not None
        assert outcome.request["pending"]["asked_because"] == reason
        outcome = await run.answer(True)
    assert outcome.status == "completed"
    human = [entry for entry in env.audit() if entry["reason"] == "human"]
    assert [entry["asked_because"] for entry in human] == expected


async def test_explicit_saved_step_grant_skips_only_the_second_prompt(tmp_path: Path) -> None:
    from coscribe.config import Settings
    from coscribe.tools import ScheduledTriggerStore, create_trigger
    from coscribe.workflows import TaskSource

    step = _agent(tools=["Read"])
    script = [
        _calls(("Read", {"path": "in.txt"})),
        _calls(("Write", {"path": "out.txt", "content": "three urgent mails"})),
        _says("Wrote the summary."),
    ]
    env = Env(tmp_path, script * 2)
    settings = Settings(state_dir=tmp_path / "state", workspace_root=tmp_path)
    store = ScheduledTriggerStore(settings.state_dir)
    task = create_trigger(
        store,
        name="Sort",
        kind="manual",
        at="",
        prompt="",
        workflow={"version": 2, "steps": [step]},
    )
    first = env.run([step], mode="manual")
    second = WorkflowRun(first.workflow, first.ctx, env.checkpointer, "run-2", env.records.append)
    counts = []
    for run in (first, second):
        if run is second:
            TaskSource(store).edit_write(
                settings, task.trigger_id, "sort", 1, str(tmp_path / "out.txt"), True
            )
        live, started, _ = store.start_run(task.trigger_id, "manual")
        run.ctx.saved_write = TaskSource(store).write_check(settings, live, started, tmp_path)
        outcome = await run.start({})
        count = 0
        while outcome.status == "waiting":
            count += 1
            outcome = await run.answer(True)
        counts.append(count)
        assert outcome.status == "completed"
    assert counts == [1, 0]
    assert env.ran == ["read in.txt", "write out.txt"] * 2


@pytest.mark.parametrize(
    "suffix,writer",
    [
        ("md", "Write"), ("csv", "Write"), ("docx", "WriteDocument"),
        ("xlsx", "WriteCells"), ("pptx", "WritePresentation"), ("log", "Write"),
    ],
)
async def test_report_permission_counts_and_exact_undo(
    tmp_path: Path, suffix: str, writer: str
) -> None:
    from coscribe.config import Settings
    from coscribe.tools import ScheduledTriggerStore, create_trigger
    from coscribe.workflows import TaskSource
    from tests.test_office_revision_checks import _cells, _conversation

    root = tmp_path / "workspace"
    tools = _conversation(root, "reports")
    path = root / f"report.{suffix}"
    settings = Settings(state_dir=tmp_path / "state", workspace_root=root)
    store = ScheduledTriggerStore(settings.state_dir)
    step = _agent(tools=["Read"])
    task = create_trigger(
        store, name="Report", kind="manual", at="", prompt="",
        workflow={"version": 2, "steps": [step]},
    )
    source = TaskSource(store)
    counts = []
    for value in ("first", "second"):
        args = {"blocks": _cells(value)} if writer == "WriteCells" else {"content": value}
        calls = [_calls(("Read", {"path": path.name}))] if path.exists() else []
        calls += [_calls((writer, {"path": path.name, **args, "overwrite": True})), _says("Done")]
        env = Env(tmp_path, calls)
        env.tools = [tools["Read"], tools[writer]]
        run = env.run([step])
        if value == "second":
            before = path.read_bytes()
            if suffix == "log":
                with pytest.raises(ValueError):
                    source.edit_write(settings, task.trigger_id, "sort", 1, str(path), True)
            else:
                source.edit_write(settings, task.trigger_id, "sort", 1, str(path), True)
        live, started, _ = store.start_run(task.trigger_id, "manual")
        run.ctx.saved_write = source.write_check(settings, live, started, root)
        outcome = await run.start({})
        count = 0
        while outcome.status == "waiting":
            count += 1
            outcome = await run.answer(True)
        assert outcome.status == "completed"
        counts.append(count)
    assert counts == [1, int(suffix == "log")]
    assert path.read_bytes() != before
    if suffix != "log":
        assert (store.root / f"{task.trigger_id}.previous.{suffix}").read_bytes() == before

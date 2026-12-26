"""Saved write consent follows the exact step and its workspace on each run."""

from pathlib import Path

import pytest

from coscribe.config import Settings
from coscribe.tools import ScheduledTriggerStore, create_trigger
from coscribe.workflow_spec import AgentStep
from coscribe.workflows import AgentCall, TaskSource, step_write
from tests.test_workflow_agent_runner import _agent


@pytest.fixture
def saved(tmp_path: Path):
    settings = Settings(state_dir=tmp_path / "state", workspace_root=tmp_path)
    store = ScheduledTriggerStore(settings.state_dir)
    step = AgentStep(**_agent(tools=["Read"]))
    task = create_trigger(
        store,
        name="Sort",
        kind="manual",
        at="",
        prompt="",
        workflow={"version": 2, "steps": [step.model_dump(mode="json")]},
    )
    TaskSource(store).edit_write(
        settings, task.trigger_id, step.id, 1, str(tmp_path / "out.txt"), True
    )
    live, run, _ = store.start_run(task.trigger_id, "manual")
    check = TaskSource(store).write_check(settings, live, run, tmp_path)
    call = AgentCall("call", "Write", {"path": "out.txt", "content": "report"}, "WRITE_LOCAL")
    assert check(step, call)
    return check, step, call, settings, store, task.trigger_id


def test_new_step_version_asks(saved):
    check, step, call, *_ = saved
    assert not check(step.model_copy(update={"goal": "Do something else"}), call)


def test_different_resolved_file_asks(saved):
    check, step, call, *_ = saved
    call.args["path"] = "other.txt"
    assert not check(step, call)


def test_changed_overwrite_policy_asks(saved):
    check, step, call, *_ = saved
    call.args["overwrite"] = False
    assert not check(step, call)


def test_folder_grant_changes_ask(saved, tmp_path: Path):
    check, step, call, _, store, task_id = saved
    store.grant(task_id, "folders", str(tmp_path / "another"))
    assert not check(step, call)


def test_another_local_account_asks(saved, monkeypatch: pytest.MonkeyPatch):
    check, step, call, *_ = saved
    monkeypatch.setattr(step_write, "_account", lambda: "another user")
    assert not check(step, call)


def test_revoking_the_grant_applies_to_running_tasks(saved, tmp_path: Path):
    check, step, call, settings, store, task_id = saved
    (tmp_path / "out.txt").write_text("previous", encoding="utf-8")
    assert check(step, call)
    assert not (store.root / f"{task_id}.previous.txt").exists()
    TaskSource(store).edit_write(settings, task_id, step.id, 1, None, False)
    assert not check(step, call)


@pytest.mark.parametrize("name", ["Delete", "Send", "RunCommand"])
def test_other_actions_cannot_reuse_the_write_grant(saved, name: str):
    check, step, call, *_ = saved
    assert not check(step, AgentCall("other", name, call.args, "WRITE_LOCAL"))


async def test_failed_write_preserves_the_last_successful_undo(tmp_path: Path):
    from coscribe.tools import build_file_tools
    from tests.test_workflow_agent_runner import Env, _calls, _says

    settings = Settings(state_dir=tmp_path / "state", workspace_root=tmp_path)
    store = ScheduledTriggerStore(settings.state_dir)
    step = _agent(tools=["Read"])
    task = create_trigger(
        store,
        name="Report",
        kind="manual",
        at="",
        prompt="",
        workflow={"version": 2, "steps": [step]},
    )
    report = tmp_path / "out.txt"
    report.write_bytes(b"first")
    undo = store.root / f"{task.trigger_id}.previous.txt"
    TaskSource(store).edit_write(settings, task.trigger_id, "sort", 1, str(report), True)
    for read_first, content in [(True, "second"), (False, "refused")]:
        script = [_calls(("Read", {"path": "out.txt"}))] if read_first else []
        script += [_calls(("Write", {"path": "out.txt", "content": content})), _says("Done.")]
        env = Env(tmp_path, script)
        env.tools = [t for t in build_file_tools(tmp_path) if t.__name__ in ("Read", "Write")]
        run = env.run([step])
        live, started, _ = store.start_run(task.trigger_id, "manual")
        run.ctx.saved_write = TaskSource(store).write_check(settings, live, started, tmp_path)
        assert (await run.start({})).status == "completed"
        assert report.read_bytes() == b"second"
        assert undo.read_bytes() == b"first"


def test_runs_in_the_same_clock_tick_use_only_their_own_grant(
    saved, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    from coscribe.tools.bookkeeping import scheduled_tasks

    _, step, call, settings, store, task_id = saved
    task = store.load(task_id)
    tick = task.step_write["after"]
    monkeypatch.setattr(scheduled_tasks, "_now_iso", lambda: tick)
    live, started, _ = store.start_run(task_id, "manual")
    assert TaskSource(store).write_check(settings, live, started, tmp_path)(step, call)
    restored = store.load(task_id)
    assert TaskSource(store).write_check(settings, restored, restored.runs[-1], tmp_path)(
        step, call
    )
    TaskSource(store).edit_write(settings, task_id, step.id, 1, str(tmp_path / "out.txt"), True)
    current = store.load(task_id)
    assert not TaskSource(store).write_check(settings, current, current.runs[-1], tmp_path)(
        step, call
    )


@pytest.mark.skipif(step_write.os.name != "nt", reason="Windows process token")
def test_windows_identity_uses_the_process_sid(monkeypatch: pytest.MonkeyPatch):
    identity = step_write._account()
    assert identity.startswith("sid:01")
    monkeypatch.setenv("USERDOMAIN", "changed")
    monkeypatch.setenv("USERPROFILE", "changed")
    assert step_write._account() == identity


@pytest.mark.parametrize(
    ("suffix", "writer"), [("docx", "WriteDocument"), ("pptx", "WritePresentation")]
)
def test_partial_office_zip_preserves_report_and_previous_copy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, suffix: str, writer: str
) -> None:
    from contextvars import copy_context
    from zipfile import ZipFile

    from tests.test_office_revision_checks import _conversation

    root = tmp_path / "workspace"
    tools = _conversation(root, "reports")
    report = root / f"weekly.{suffix}"
    store = ScheduledTriggerStore(tmp_path / "state")
    store.root.mkdir(parents=True, exist_ok=True)
    undo = store.root / f"sales.previous.{suffix}"
    tools[writer](path=report.name, content="First")
    first = report.read_bytes()
    run = copy_context()
    run.run(store.reserve_report_undo, "sales", report, True)
    run.run(tools[writer], path=report.name, content="Second")
    second = report.read_bytes()
    assert first != second

    streams = []
    original = ZipFile.writestr

    def interrupt(archive, *args, **kwargs):
        if hasattr(archive.fp, "name"):
            streams.append(archive.fp)
        original(archive, *args, **kwargs)
        raise OSError("disk full during ZIP write")

    unlink = Path.unlink

    def check_closed(path, *args, **kwargs):
        if path.name.startswith(f".{report.name}.") and path.suffix == ".tmp":
            assert all(stream.closed for stream in streams)
        return unlink(path, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", check_closed)
    monkeypatch.setattr(ZipFile, "writestr", interrupt)
    with pytest.raises(OSError, match="disk full during ZIP write"):
        run.run(tools[writer], path=report.name, content="Third")
    assert not list(root.glob(".*.tmp"))
    assert not list(store.root.glob(".*.tmp"))
    assert report.read_bytes() == second
    assert undo.read_bytes() == first


@pytest.mark.usefixtures("workbook_rebuild")
def test_failed_recalculation_leaves_both_the_workbook_and_previous_undo_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextvars import copy_context

    from coscribe.tools.office.xlsx import build
    from tests.test_office_revision_checks import _cells, _conversation

    root = tmp_path / "workspace"
    tools = _conversation(root, "reports")
    report = root / "weekly.xlsx"
    store = ScheduledTriggerStore(tmp_path / "state")
    store.root.mkdir(parents=True, exist_ok=True)
    tools["WriteCells"](path=report.name, blocks=_cells("First"), overwrite=True)
    original = report.read_bytes()
    run = copy_context()
    run.run(store.reserve_report_undo, "sales", report, True)

    undo = store.root / "sales.previous.xlsx"
    undo.write_bytes(b"earlier undo")

    def fail(target: Path, *, before: dict[tuple[str, str, str], object], **source: Path) -> None:
        assert source == {"original": report}
        assert before["Sheet", "cell", "A1"] == ("s", "First")
        assert target != report and target.is_file()
        assert report.read_bytes() == original
        raise OSError("formula cache failed")

    monkeypatch.setattr(build, "recalculate", fail)
    with pytest.raises(OSError, match="formula cache failed"):
        run.run(tools["WriteCells"], path=report.name, blocks=_cells("Second"), overwrite=True)
    assert report.read_bytes() == original
    assert undo.read_bytes() == b"earlier undo"

"""Saved write consent follows the exact step and its workspace on each run."""

from pathlib import Path

import pytest

from coscribe.config import Settings
from coscribe.tools import ScheduledTriggerStore, create_trigger
from coscribe.workflow_spec import AgentStep
from coscribe.workflows import AgentCall, edit_write, step_write, write_check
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
    edit_write(store, settings, task.trigger_id, step.id, 1, str(tmp_path / "out.txt"), True)
    live, run, _ = store.start_run(task.trigger_id, "manual")
    check = write_check(store, settings, live, run, tmp_path)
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
    assert (store.root / f"{task_id}.previous.txt").read_bytes() == b"previous"
    edit_write(store, settings, task_id, step.id, 1, None, False)
    assert not check(step, call)


@pytest.mark.parametrize("name", ["Delete", "Send", "RunCommand"])
def test_other_actions_cannot_reuse_the_write_grant(saved, name: str):
    check, step, call, *_ = saved
    assert not check(step, AgentCall("other", name, call.args, "WRITE_LOCAL"))

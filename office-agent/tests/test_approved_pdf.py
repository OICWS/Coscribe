"""The run store and bound PDF tool across two attempts of one scheduled run."""

from pathlib import Path
from typing import Any

import pytest

from coscribe.tools import ScheduledTriggerStore, WorkspaceScope, create_trigger
from coscribe.tools.bookkeeping.scheduled_run import ScheduledRun
from coscribe.tools.office.pdf import PdfToolkit
from coscribe.workflows import StepContext, parse_workflow

from .test_pdf_edit import _pdf


def _plan(source: str = "new.pdf", save_as: str = "") -> dict[str, Any]:
    op = {"op": "insert", "from": source, "at": 2}
    args = {"path": "book.pdf", "ops": [op], "save_as": save_as}
    ask = {"id": "check", "kind": "approval", "title": "Review", "message": "Insert the page?"}
    edit = {"id": "edit", "kind": "tool", "title": "Insert", "tool": "EditPdf", "args": args}
    return {"steps": [ask, edit]}


async def test_a_previous_attempt_cannot_publish_after_a_run_reopens(tmp_path: Path) -> None:
    from coscribe.runtime_lg.approved_pdf import approved_insert

    store = ScheduledTriggerStore(tmp_path / "state")
    trigger = create_trigger(
        store, name="Insert", kind="manual", at="", prompt="", workflow=_plan()
    )
    tid = trigger.trigger_id
    task, run, _ = store.start_run(tid, "manual")
    _pdf(tmp_path / "book.pdf", ["original"])
    _pdf(tmp_path / "new.pdf", ["additional"])
    tools = {"EditPdf": PdfToolkit(tmp_path).modify_pdf}
    ctx = StepContext(tools, tmp_path, store.state_dir, lambda _: None)
    ctx.file_scope = lambda: WorkspaceScope(tmp_path)
    edit = await approved_insert(store, task, run, parse_workflow(task.workflow), ctx)
    stored = ScheduledRun.from_dict(run.to_dict(private=True))
    assert edit and stored.pdf_insert and "pdf_insert" not in stored.to_dict()
    assert not ctx.adds_steps
    assert stored.pdf_insert["operation_id"] == f"{run.thread_id}/edit"
    assert stored.pdf_insert["attempt"] == 1
    store.record_step(tid, run.run_id, {"step_id": "check", "status": "done"})
    with pytest.raises(ValueError, match="still going"):
        store.reopen_run(tid, run.run_id)
    store.finish_run(tid, run.run_id, "failed")
    again = store.reopen_run(tid, run.run_id)
    assert again.status == "running" and again.finished_at is None and not again.queued
    assert again.pdf_insert == {**stored.pdf_insert, "attempt": 2}
    before = (tmp_path / "book.pdf").read_bytes()
    with pytest.raises(ValueError, match="new run"):
        ctx.tools["EditPdf"](**edit.args)
    assert (tmp_path / "book.pdf").read_bytes() == before


def test_recovery_requires_the_same_destination_and_current_permission(tmp_path: Path) -> None:
    from coscribe.tools.office.pdf import ApprovedInsert

    scope = WorkspaceScope(tmp_path)
    book, page = tmp_path / "book.pdf", tmp_path / "new.pdf"
    _pdf(book, ["original"])
    _pdf(page, ["additional"])
    edit = ApprovedInsert(lambda: scope, _plan()["steps"][1]["args"], {}, lambda _: None)
    edit.capture()
    edit.apply(book, book, page)
    assert edit.evidence["verified"] is True
    scope = WorkspaceScope(tmp_path, protected=[book])
    with pytest.raises(PermissionError):
        edit.reconcile()
    scope = WorkspaceScope(tmp_path / "another")
    (scope.root / book.name).write_bytes(book.read_bytes())
    with pytest.raises(ValueError, match="verify"):
        edit.reconcile()

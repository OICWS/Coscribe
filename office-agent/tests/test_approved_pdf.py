"""The run store and bound PDF tool across two attempts of one scheduled run."""

import hashlib
import json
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


@pytest.mark.parametrize("change", ["attempt", "grant"])
async def test_a_late_worker_cannot_publish(tmp_path: Path, change: str) -> None:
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
    if change == "grant":
        store.grant(tid, "folders", str(tmp_path))
    else:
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
    identity = {"operation_id": "run/edit", "actor": "scheduled:test", "action": "approved"}
    edit = ApprovedInsert(lambda: scope, _plan()["steps"][1]["args"], identity, lambda _: None)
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


def test_the_same_operation_cannot_authorize_a_different_position(tmp_path: Path) -> None:
    from coscribe.tools.office.pdf import ApprovedInsert

    book, page = tmp_path / "book.pdf", tmp_path / "new.pdf"
    _pdf(book, ["cover", "end"])
    _pdf(page, ["signed"])
    original = book.read_bytes()
    identity = {"operation_id": "run/edit", "actor": "scheduled:test", "action": "approved"}
    args = _plan()["steps"][1]["args"]
    first = ApprovedInsert(lambda: WorkspaceScope(tmp_path), args, identity, lambda _: None)
    first.capture()
    changed = _plan()["steps"][1]["args"]
    changed["ops"][0]["at"] = 1
    retry = ApprovedInsert(
        lambda: WorkspaceScope(tmp_path), changed, first.evidence, lambda _: None
    )
    with pytest.raises(ValueError, match="changed"):
        retry.apply(book, book, page)
    assert book.read_bytes() == original


async def test_reopen_a_0074_receipt_without_reinserting(tmp_path: Path) -> None:
    from coscribe.runtime_lg.approved_pdf import approved_insert

    store = ScheduledTriggerStore(tmp_path / "state")
    tid = create_trigger(
        store, name="Insert", kind="manual", at="", prompt="", workflow=_plan()
    ).trigger_id
    task, run, _ = store.start_run(tid, "manual")
    store.record_step(tid, run.run_id, {"step_id": "check", "status": "done"})
    book, page = tmp_path / "book.pdf", tmp_path / "new.pdf"
    _pdf(book, ["cover", "end"])
    _pdf(page, ["signed"])

    # Encode the original 0074 record independently of the current receipt writer.
    source = hashlib.sha256(book.read_bytes()).hexdigest()
    paths = [str(book.resolve()), str(page.resolve()), str(book.resolve())]
    binding = [
        task.workflow,
        task.environment,
        task.approval_mode,
        task.permissions,
        run.inputs,
        "EditPdf/insert-v1",
        run.thread_id,
        run.workspace_id,
    ]
    toolkit = PdfToolkit(tmp_path)
    report = toolkit.modify_pdf(**_plan()["steps"][1]["args"])
    report.pop("path")
    saved = book.read_bytes()
    legacy = {
        "operation_id": f"{run.thread_id}/edit",
        "attempt": 1,
        "action": hashlib.sha256(json.dumps(binding, sort_keys=True).encode()).hexdigest(),
        "base": {
            "binding": hashlib.sha256(json.dumps(paths).encode()).hexdigest(),
            "source": source,
            "insert": hashlib.sha256(page.read_bytes()).hexdigest(),
            "target": source,
        },
        "expected": hashlib.sha256(saved).hexdigest(),
        "report": report,
        "verified": True,
    }
    store.record_evidence(tid, run.run_id, pdf_insert=legacy)
    store.finish_run(tid, run.run_id, "failed")
    resumed = store.reopen_run(tid, run.run_id)
    ctx = StepContext({"EditPdf": toolkit.modify_pdf}, tmp_path, store.state_dir, lambda _: None)
    ctx.file_scope = lambda: WorkspaceScope(tmp_path)
    edit = await approved_insert(store, task, resumed, parse_workflow(task.workflow), ctx)
    assert edit and not edit.stop()
    assert edit.reconcile() == report
    assert book.read_bytes() == saved
    assert resumed.pdf_insert and resumed.pdf_insert["operation_id"] == legacy["operation_id"]
    assert resumed.pdf_insert["attempt"] == 2
    assert resumed.pdf_insert["request"].startswith("v1:")

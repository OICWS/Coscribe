"""Kill only the disposable writer process, then resume through the scheduled-task API."""

import asyncio
import hashlib
import multiprocessing
import os
from pathlib import Path
from threading import Event
from typing import Any

import pytest
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

from coscribe.runtime_lg.scheduled_tasks import _RelaySocket
from coscribe.tools import ScheduledTriggerStore, _document_commit
from coscribe.tools.office.pdf import ApprovedInsert, PdfToolkit

from ..test_pdf_edit import _pdf, _texts
from .helpers import FakeToolCallingChatModel, _client_lg, _wait_for_run_status
from .test_scheduled_pdf import _advance, _start


def _no_render(*args: Any, **kwargs: Any) -> None:
    pytest.fail("A claimed insertion must reconcile without rendering another candidate")


def _inputs(root: Path) -> tuple[str, str]:
    def digest(name: str) -> str:
        return hashlib.sha256((root / "workspace" / name).read_bytes()).hexdigest()

    return digest("book.pdf"), digest("new.pdf")


def _writer(root: Path, cut: str, save_as: str) -> None:
    book = root / "workspace" / (save_as or "book.pdf")
    edit, replace = PdfToolkit.modify_pdf, _document_commit.replace_with_retry
    send = _RelaySocket.send_json
    save = ScheduledTriggerStore._save

    def record(store: ScheduledTriggerStore, task: Any) -> None:
        run = task.runs[0]
        proof = run.pdf_insert or {}
        if (
            (cut == "before_answer" and proof.get("decision"))
            or (cut == "before_claim" and proof.get("expected"))
            or (cut == "before_delivery" and run.files)
        ):
            os._exit(73)
        save(store, task)
        if (cut == "after_answer" and proof.get("decision")) or (cut == "finish" and run.files):
            os._exit(73)

    async def relay(socket: _RelaySocket, data: dict[str, Any]) -> None:
        step = data.get("record", {})
        done = step.get("step_id") == "edit" and step.get("status") == "done"
        if done and cut == "before_event":
            os._exit(73)
        await send(socket, data)
        if done and cut == "after_event":
            os._exit(73)

    # Leave the last pause on disk or wait for the resumed checkpoint before exit.
    async def hold(*args: Any, **kwargs: Any) -> None:
        await asyncio.Event().wait()

    saved = Event()
    put = AsyncSqliteSaver.aput

    async def checkpoint(*args: Any, **kwargs: Any) -> Any:
        result = await put(*args, **kwargs)
        saved.set()
        return result

    def modify(*args: Any, **kwargs: Any) -> Any:
        if cut == "pending":
            os._exit(73)
        assert saved.wait(15)
        if cut == "staging":
            os._exit(73)
        result = edit(*args, **kwargs)
        if cut == "receipt":
            os._exit(73)
        return result

    def publish(stage: Path, target: Path) -> None:
        if target == book and cut == "intent":
            os._exit(73)
        replace(stage, target)
        if target == book and cut in {"replaced", "external"}:
            os._exit(73)

    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("PYTHON_KEYRING_BACKEND", "keyring.backends.fail.Keyring")
        with _client_lg(root, patch, FakeToolCallingChatModel(responses=[])) as client:
            ids = _start(client, book.parent, save_as)
            (root / "inputs").write_text(" ".join(_inputs(root)), encoding="utf-8")
            (root / "ids").write_text(" ".join(ids), encoding="utf-8")
            patch.setattr(ScheduledTriggerStore, "_save", record)
            if cut == "pending":
                patch.setattr(AsyncSqliteSaver, "aput", hold)
                patch.setattr(AsyncSqliteSaver, "aput_writes", hold)
            else:
                patch.setattr(AsyncSqliteSaver, "aput", checkpoint)
            patch.setattr(PdfToolkit, "modify_pdf", modify)
            patch.setattr(_document_commit, "replace_with_retry", publish)
            patch.setattr(_RelaySocket, "send_json", relay)
            _advance(client, ids, approved=True)


def _interrupt(tmp_path: Path, cut: str, save_as: str = "") -> tuple[str, str]:
    worker = multiprocessing.get_context("spawn").Process(
        target=_writer, args=(tmp_path, cut, save_as)
    )
    worker.start()
    worker.join(90)
    if worker.is_alive():
        worker.kill()
        worker.join()
        pytest.fail(f"Writer did not reach {cut}")
    assert worker.exitcode == 73
    tid, rid = (tmp_path / "ids").read_text(encoding="utf-8").split()
    return tid, rid


@pytest.mark.parametrize("save_as", ["", "out.pdf"], ids=["in_place", "copy"])
@pytest.mark.parametrize(
    "cut",
    [
        "before_claim",
        "intent",
        "replaced",
        "receipt",
        "before_event",
        "after_event",
        "before_delivery",
        "finish",
        "external",
    ],
)
def test_one_insert_across_process_loss(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, cut: str, save_as: str
) -> None:
    tid, rid = _interrupt(tmp_path, cut, save_as)
    book = tmp_path / "workspace" / (save_as or "book.pdf")
    original, inserted = ["cover", "end"], ["cover", "signed", "end"]
    before_replace = cut in {"before_claim", "intent"}
    inputs = (tmp_path / "inputs").read_text(encoding="utf-8").split()
    if save_as or before_replace:
        assert list(_inputs(tmp_path)) == inputs
    if save_as and before_replace:
        assert not book.exists()
    else:
        assert _texts(book) == (original if before_replace else inserted)
    if cut == "external":
        _pdf(book, inserted, title="External rewrite")
    before = book.read_bytes() if book.exists() else None
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        assert _wait_for_run_status(client, tid, rid)["status"] == "failed"
        task = ScheduledTriggerStore(tmp_path / "state").load(tid)
        assert task is not None
        run = task.find_run(rid)
        assert run and run.pdf_insert
        assert ("expected" in run.pdf_insert) == (cut != "before_claim")
        unverified = before_replace or cut in {"replaced", "external"}
        assert bool(run.pdf_insert.get("verified")) == (not unverified)
        assert bool(run.files) == (cut == "finish")
        if cut != "before_claim":
            monkeypatch.setattr(ApprovedInsert, "prepare", _no_render)
        retry = _advance(client, (tid, rid), "retry")
        if cut in {"intent", "external"}:
            assert retry["status"] == "failed" and "verify" in retry["error"].lower()
        else:
            assert retry["status"] == "completed", retry
            assert [file["path"] for file in retry["files"]] == [book.name]
        if cut != "before_claim":
            assert (book.read_bytes() if book.exists() else None) == before
        if not (cut == "intent" and save_as):
            assert _texts(book) == (original if cut == "intent" else inserted)
        if save_as:
            assert list(_inputs(tmp_path)) == inputs

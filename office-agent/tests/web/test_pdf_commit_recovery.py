"""Kill only the disposable writer process, then resume through the scheduled-task API."""

import multiprocessing
import os
from pathlib import Path
from threading import Event
from typing import Any

import pytest
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

from coscribe.tools import ScheduledTriggerStore
from coscribe.tools.office.pdf import PdfToolkit

from ..test_pdf_edit import _pdf, _texts
from .helpers import FakeToolCallingChatModel, _client_lg, _wait_for_run_status
from .test_scheduled_pdf import _advance, _start


def _writer(root: Path, cut: str) -> None:
    book = root / "workspace/book.pdf"
    edit, replace = PdfToolkit.modify_pdf, Path.replace
    finish = ScheduledTriggerStore.finish_run

    # Cut after the resume checkpoint is durable, as in the approved-retry control.
    saved = Event()
    put = AsyncSqliteSaver.aput

    async def checkpoint(*args: Any, **kwargs: Any) -> Any:
        result = await put(*args, **kwargs)
        saved.set()
        return result

    def modify(*args: Any, **kwargs: Any) -> Any:
        assert saved.wait(15)
        if cut == "staging":
            os._exit(73)
        result = edit(*args, **kwargs)
        if cut == "receipt":
            os._exit(73)
        return result

    def publish(stage: Path, target: Path) -> Path:
        if target == book and cut == "intent":
            os._exit(73)
        saved = replace(stage, target)
        if target == book and cut in {"replaced", "external"}:
            os._exit(73)
        return saved

    def complete(
        store: ScheduledTriggerStore, tid: str, rid: str, status: str, *args: Any, **kwargs: Any
    ) -> Any:
        if status == "completed" and cut == "finish":
            os._exit(73)
        return finish(store, tid, rid, status, *args, **kwargs)

    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("PYTHON_KEYRING_BACKEND", "keyring.backends.fail.Keyring")
        with _client_lg(root, patch, FakeToolCallingChatModel(responses=[])) as client:
            ids = _start(client, book.parent)
            (root / "ids").write_text(" ".join(ids), encoding="utf-8")
            patch.setattr(AsyncSqliteSaver, "aput", checkpoint)
            patch.setattr(PdfToolkit, "modify_pdf", modify)
            patch.setattr(Path, "replace", publish)
            patch.setattr(ScheduledTriggerStore, "finish_run", complete)
            _advance(client, ids, approved=True)


@pytest.mark.parametrize("cut", ["staging", "intent", "replaced", "receipt", "finish", "external"])
def test_one_insert_across_process_loss(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, cut: str
) -> None:
    worker = multiprocessing.get_context("spawn").Process(target=_writer, args=(tmp_path, cut))
    worker.start()
    worker.join(90)
    if worker.is_alive():
        worker.kill()
        worker.join()
        pytest.fail(f"Writer did not reach {cut}")
    assert worker.exitcode == 73
    tid, rid = (tmp_path / "ids").read_text(encoding="utf-8").split()
    book = tmp_path / "workspace/book.pdf"
    original, inserted = ["cover", "end"], ["cover", "signed", "end"]
    assert _texts(book) == (original if cut in {"staging", "intent"} else inserted)
    if cut == "external":
        _pdf(book, inserted, title="External rewrite")
    before = book.read_bytes()
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        assert _wait_for_run_status(client, tid, rid)["status"] == "failed"
        task = ScheduledTriggerStore(tmp_path / "state").load(tid)
        assert task is not None
        run = task.find_run(rid)
        assert run and run.pdf_insert
        assert ("expected" in run.pdf_insert) == (cut != "staging")
        assert bool(run.pdf_insert.get("verified")) == (cut in {"receipt", "finish"})
        retry = _advance(client, (tid, rid), "retry")
        if cut in {"intent", "external"}:
            assert retry["status"] == "failed" and "verify" in retry["error"].lower()
        else:
            assert retry["status"] == "completed", retry
        if cut != "staging":
            assert book.read_bytes() == before
        assert _texts(book) == (original if cut == "intent" else inserted)

"""One explicit approval and a single PDF insertion using the real scheduled run API."""

from pathlib import Path
from threading import Event
from typing import Any

import pytest

from coscribe.runtime_lg import reconcile_interrupted_runs
from coscribe.tools import ScheduledTriggerStore
from coscribe.tools.office.pdf import PdfToolkit

from ..test_approved_pdf import _plan
from ..test_pdf_edit import _pdf, _texts
from .helpers import FakeToolCallingChatModel, _client_lg, _wait_for_run_status


def _start(client: Any, root: Path, save_as: str = "") -> tuple[str, str]:
    root.mkdir(exist_ok=True)
    _pdf(root / "book.pdf", ["cover", "end"])
    _pdf(root / "new.pdf", ["signed"])
    data = {"name": "Insert", "kind": "manual", "at": "", "workflow": _plan(save_as=save_as)}
    tid = client.post("/api/scheduled-tasks", json=data).json()["trigger_id"]
    rid = client.post(f"/api/scheduled-tasks/{tid}/run", json={}).json()["run"]["run_id"]
    assert _wait_for_run_status(client, tid, rid)["status"] == "needs_approval"
    return tid, rid


def _advance(
    client: Any, ids: tuple[str, str], action: str = "answer", **payload: Any
) -> dict[str, Any]:
    tid, rid = ids
    result = client.post(f"/api/scheduled-tasks/{tid}/runs/{rid}/{action}", json=payload)
    assert result.status_code == 200, result.text
    return _wait_for_run_status(client, tid, rid)


@pytest.mark.parametrize("change", ["input", "position", "plan", "destination", "permission"])
def test_a_pause_does_not_authorize_different_work(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, change: str
) -> None:
    root = tmp_path / "workspace"
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        ids = _start(client, root, "out.pdf" if change == "destination" else "")
        if change == "input":
            _pdf(root / "new.pdf", ["substituted"])
        if change == "position":
            _pdf(root / "book.pdf", ["preface", "cover", "end"])
        if change == "plan":
            _pdf(root / "different.pdf", ["substituted"])
            result = client.patch(
                f"/api/scheduled-tasks/{ids[0]}", json={"workflow": _plan("different.pdf")}
            )
            assert result.status_code == 200, result.text
        if change == "permission":
            ScheduledTriggerStore(tmp_path / "state").grant(ids[0], "folders", str(tmp_path))
        if change == "destination":
            _pdf(root / "out.pdf", ["other"])
        before = {f.name: f.read_bytes() for f in root.glob("*.pdf")}
        run = _advance(client, ids, approved=True)
        assert run["status"] == "failed" and "new run" in run["error"].lower()
        assert {f.name: f.read_bytes() for f in root.glob("*.pdf")} == before


@pytest.mark.parametrize("cut", ["before", "after", "external"])
def test_retry_after_replacement_does_not_insert_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, cut: str
) -> None:
    root = tmp_path / "workspace"
    dst = root / "book.pdf"
    replace = Path.replace

    def lose_acknowledgement(self: Path, target: Any) -> Path:
        if target == dst and cut == "before":
            raise OSError("interrupted before replacement")
        out = replace(self, target)
        if out == dst:
            raise OSError("lost the acknowledgement after replacement")
        return out

    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        ids = _start(client, root)
        with monkeypatch.context() as failure:
            failure.setattr(Path, "replace", lose_acknowledgement)
            assert _advance(client, ids, approved=True)["status"] == "failed"
        assert _texts(dst) == (["cover", "end"] if cut == "before" else ["cover", "signed", "end"])
    if cut == "external":
        _pdf(dst, ["cover", "signed", "end"], title="New version")
    before = dst.read_bytes()
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        resumed = _advance(client, ids, "retry")
        assert resumed["status"] == ("completed" if cut == "after" else "failed"), resumed
        assert dst.read_bytes() == before
        if cut != "after":
            assert "verify" in resumed["error"].lower()
        else:
            assert resumed["steps"][-1]["output"]["pages"] == 3


def test_only_approving_a_new_run_can_insert_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "workspace"
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        ids = _start(client, root)
        store = ScheduledTriggerStore(tmp_path / "state")
        stale = store.load(ids[0])
        assert stale is not None
        task = f"/api/scheduled-tasks/{ids[0]}"
        run = _advance(client, ids, approved=True)
        assert run["status"] == "completed" and "pdf_insert" not in run
        stale.name = "Renamed during the insert"
        store.save(stale)
        assert _wait_for_run_status(client, *ids)["status"] == "completed"
        url = f"{task}/runs/{ids[1]}/answer"
        assert client.post(url, json={"approved": True}).status_code == 409
        assert _advance(client, ids, "retry", step_id="edit")["status"] == "completed"
        assert _texts(root / "book.pdf") == ["cover", "signed", "end"]
        # A completed graph can outlive a crash before the run's last status save.
        store.reopen_run(*ids)
        assert reconcile_interrupted_runs(store.state_dir) == 1
        rid = client.post(task + "/run", json={}).json()["run"]["run_id"]
        assert _wait_for_run_status(client, ids[0], rid)["status"] == "needs_approval"
        assert _advance(client, (ids[0], rid), approved=True)["status"] == "completed"
        interrupted = _advance(client, ids, "retry")
        assert interrupted["status"] == "failed" and "verify" in interrupted["error"].lower()
        assert _texts(root / "book.pdf") == ["cover", "signed", "signed", "end"]


def test_approval_can_be_declined_then_requested_again_for_a_copy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "workspace"
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        ids = _start(client, root, "out.pdf")
        original = (root / "book.pdf").read_bytes()
        assert "Not approved" in _advance(client, ids, approved=False)["error"]
        assert _advance(client, ids, "retry")["status"] == "needs_approval"
        assert not (root / "out.pdf").exists()
        run = _advance(client, ids, approved=True)
        assert run["status"] == "completed"
        activity = run["steps"][-1]["file_activity"]
        assert {(Path(item["path"]).name, item["action"]) for item in activity} == {
            ("book.pdf", "read"),
            ("new.pdf", "read"),
            ("out.pdf", "created"),
        }
        assert (
            _advance(client, ids, "retry", step_id="edit")["steps"][-1]["file_activity"] == activity
        )
        assert _texts(root / "out.pdf") == ["cover", "signed", "end"]
        assert (root / "book.pdf").read_bytes() == original


@pytest.mark.parametrize("decision", ["pending", "declined"])
def test_a_retry_cannot_skip_a_newer_approval(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, decision: str
) -> None:
    root = tmp_path / "workspace"
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        ids = _start(client, root)
        book, page = root / "book.pdf", root / "new.pdf"
        original, signed = book.read_bytes(), page.read_bytes()
        # The first approval reached the edit, so a checkpoint for that step exists.
        _pdf(page, ["substituted"])
        assert _advance(client, ids, approved=True)["status"] == "failed"
        page.write_bytes(signed)
        assert _advance(client, ids, "retry", step_id="check")["status"] == "needs_approval"
        if decision == "pending":
            retry = f"/api/scheduled-tasks/{ids[0]}/runs/{ids[1]}/retry"
            assert client.post(retry, json={"step_id": "edit"}).status_code == 409
            assert book.read_bytes() == original
            assert _advance(client, ids, approved=True)["status"] == "completed"
            assert _texts(book) == ["cover", "signed", "end"]
        else:
            assert "Not approved" in _advance(client, ids, approved=False)["error"]
            run = _advance(client, ids, "retry", step_id="edit")
            assert run["status"] == "failed" and "approval" in run["error"].lower()
            assert book.read_bytes() == original


@pytest.mark.parametrize("publishing", [False, True])
def test_stop_cannot_report_success_then_write_later(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, publishing: bool
) -> None:
    root = tmp_path / "workspace"
    reached, release, finished = Event(), Event(), Event()
    edit, replace = PdfToolkit.modify_pdf, Path.replace

    def pause() -> None:
        reached.set()
        assert release.wait(15)

    def worker(*args: Any, **kwargs: Any) -> Any:
        try:
            if not publishing:
                pause()
            return edit(*args, **kwargs)
        finally:
            finished.set()

    def publish(self: Path, target: Any) -> Path:
        if target == root / "book.pdf":
            pause()
        return replace(self, target)

    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        tid, rid = _start(client, root)
        monkeypatch.setattr(PdfToolkit, "modify_pdf", worker)
        monkeypatch.setattr(Path, "replace", publish)
        url = f"/api/scheduled-tasks/{tid}/runs/{rid}"
        try:
            assert client.post(url + "/answer", json={"approved": True}).status_code == 200
            assert reached.wait(15)
            stop = client.post(url + "/stop")
            assert stop.status_code == (409 if publishing else 200)
        finally:
            release.set()
        assert finished.wait(15)
        run = _wait_for_run_status(client, tid, rid)
        assert run["status"] == ("completed" if publishing else "stopped"), run
        expected = ["cover", "signed", "end"] if publishing else ["cover", "end"]
        assert _texts(root / "book.pdf") == expected
        assert not list(root.glob(".coscribe-*.tmp"))

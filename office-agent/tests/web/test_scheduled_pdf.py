"""One explicit approval and a single PDF insertion using the real scheduled run API."""

from pathlib import Path
from threading import Event
from typing import Any

import pytest

from coscribe.runtime_lg import reconcile_interrupted_runs
from coscribe.tools import ScheduledTriggerStore, _document_commit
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
    if action == "answer" and "pause_id" not in payload:
        current = _wait_for_run_status(client, tid, rid)
        if "pdf_approval" in current:
            payload["pause_id"] = current["pdf_approval"]["pause_id"]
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
        if change == "permission":
            assert "revoked" in run["error"] and not run["steps"] and not run["files"]
        else:
            assert "conflict" in run["error"].lower()
        assert {f.name: f.read_bytes() for f in root.glob("*.pdf")} == before


@pytest.mark.parametrize("cut", ["before", "after", "external"])
def test_retry_after_replacement_does_not_insert_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, cut: str
) -> None:
    root = tmp_path / "workspace"
    dst = root / "book.pdf"
    replace = _document_commit.replace_with_retry

    def lose_acknowledgement(stage: Path, target: Path) -> None:
        if target == dst and cut == "before":
            raise OSError("interrupted before replacement")
        replace(stage, target)
        if target == dst:
            raise OSError("lost the acknowledgement after replacement")

    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        ids = _start(client, root)
        with monkeypatch.context() as failure:
            failure.setattr(_document_commit, "replace_with_retry", lose_acknowledgement)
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
        previous = _wait_for_run_status(client, *ids)["pdf_approval"]["pause_id"]
        assert "Not approved" in _advance(client, ids, approved=False)["error"]
        waiting = _advance(client, ids, "retry")
        assert waiting["status"] == "needs_approval"
        assert waiting["pdf_approval"]["pause_id"] != previous
        url = f"/api/scheduled-tasks/{ids[0]}/runs/{ids[1]}/answer"
        stale = client.post(url, json={"approved": True, "pause_id": previous})
        assert stale.status_code == 409 and "expired" in stale.json()["error"]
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
    edit, replace = PdfToolkit.modify_pdf, _document_commit.replace_with_retry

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

    def publish(stage: Path, target: Path) -> None:
        if target == root / "book.pdf":
            pause()
        replace(stage, target)

    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        tid, rid = _start(client, root)
        monkeypatch.setattr(PdfToolkit, "modify_pdf", worker)
        monkeypatch.setattr(_document_commit, "replace_with_retry", publish)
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


def _receipt(root: Path, ids: tuple[str, str]) -> dict[str, Any]:
    task = ScheduledTriggerStore(root / "state").load(ids[0])
    assert task is not None
    run = task.find_run(ids[1])
    assert run and run.pdf_insert
    return run.pdf_insert


@pytest.mark.parametrize("save_as", ["", "out.pdf"], ids=["in_place", "copy"])
def test_one_answer_one_download(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, save_as: str
) -> None:
    root = tmp_path / "workspace"
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        ids = _start(client, root, save_as)
        pause = _receipt(tmp_path, ids)["pause"]["id"]
        run = _advance(client, ids, approved=True)
        assert run["status"] == "completed"
        proof = _receipt(tmp_path, ids)
        assert proof["decision"]["approved"] and proof["decision"]["pause_id"] == pause
        assert proof["verified"]
        (revision,) = run["files"]
        target = root / (save_as or "book.pdf")
        assert revision["path"] == target.name
        response = client.get(
            f"/api/threads/{run['thread_id']}/files/download", params={"path": revision["path"]}
        )
        assert response.status_code == 200 and response.content == target.read_bytes()
        assert _texts(target) == ["cover", "signed", "end"]


@pytest.mark.parametrize("save_as", ["", "out.pdf"], ids=["in_place", "copy"])
@pytest.mark.parametrize("cut", ["before_answer", "after_answer", "pending", "staging"])
def test_the_answer_survives_both_checkpoint_orders(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, cut: str, save_as: str
) -> None:
    from .test_pdf_commit_recovery import _inputs, _interrupt

    ids = _interrupt(tmp_path, cut, save_as)
    root = tmp_path / "workspace"
    original = _inputs(tmp_path)
    assert " ".join(original) == (tmp_path / "inputs").read_text(encoding="utf-8")
    assert _texts(root / "book.pdf") == ["cover", "end"]
    assert not (root / "out.pdf").exists()
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        run = _wait_for_run_status(client, *ids)
        proof = _receipt(tmp_path, ids)
        assert "expected" not in proof
        if cut == "before_answer":
            assert run["status"] == "needs_approval" and not proof.get("decision")
            retry = f"/api/scheduled-tasks/{ids[0]}/runs/{ids[1]}/retry"
            assert client.post(retry, json={}).status_code == 409
            assert _inputs(tmp_path) == original and not (root / "out.pdf").exists()
            return
        assert run["status"] == "failed"
        assert run["pdf_approval"] == {"pause_id": proof["pause"]["id"], "approved": True}
        retry = _advance(client, ids, "retry")
        assert retry["status"] == "completed", retry
        assert proof["decision"]["approved"]
        assert _receipt(tmp_path, ids)["decision"] == proof["decision"]
        assert _texts(root / (save_as or "book.pdf")) == ["cover", "signed", "end"]
        if save_as:
            assert _inputs(tmp_path) == original


def test_two_retries_after_a_lost_reply_cannot_add_another_page(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "workspace"
    reached, release = Event(), Event()
    original = PdfToolkit.modify_pdf

    def held(*args: Any, **kwargs: Any) -> Any:
        reached.set()
        assert release.wait(15)
        return original(*args, **kwargs)

    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        ids = _start(client, root)
        run = f"/api/scheduled-tasks/{ids[0]}/runs/{ids[1]}"
        client.post(run + "/answer", json={"approved": True})
        assert _wait_for_run_status(client, *ids)["status"] == "completed"
        saved = (root / "book.pdf").read_bytes()
        monkeypatch.setattr(PdfToolkit, "modify_pdf", held)
        try:
            assert client.post(run + "/retry", json={"step_id": "edit"}).status_code == 200
            assert reached.wait(15)
            assert client.post(run + "/retry", json={}).status_code == 409
        finally:
            release.set()
        assert _wait_for_run_status(client, *ids)["status"] == "completed"
        assert (root / "book.pdf").read_bytes() == saved
        assert _texts(root / "book.pdf") == ["cover", "signed", "end"]


def test_an_older_pause_without_an_id_requires_a_new_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "workspace"
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        ids = _start(client, root)
        proof = _receipt(tmp_path, ids)
        proof.pop("pause")
        ScheduledTriggerStore(tmp_path / "state").record_evidence(*ids, pdf_insert=proof)
        before = (root / "book.pdf").read_bytes()
        answer = f"/api/scheduled-tasks/{ids[0]}/runs/{ids[1]}/answer"
        response = client.post(answer, json={"approved": True})
        assert response.status_code == 409 and "new run" in response.json()["error"]
        assert _wait_for_run_status(client, *ids)["status"] == "needs_approval"
        assert (root / "book.pdf").read_bytes() == before

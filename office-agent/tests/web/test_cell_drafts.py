# ruff: noqa: E402
"""A rejected cell proposal survives restart but is never retried automatically."""

import hashlib
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
from openpyxl import Workbook, load_workbook

pytest.importorskip("langgraph")

from coscribe.coordinator import build_coordinator_agent
from coscribe.runtime import Environments
from coscribe.runtime_lg.agent import _edit_guard
from coscribe.tools.office.xlsx import build

from .helpers import FakeToolCallingChatModel, _client_lg, _settings


@pytest.mark.parametrize("guarded", [True, False])
@pytest.mark.usefixtures("workbook_rebuild")
def test_only_explicit_reapply_after_review_can_replace_the_peer_value(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, guarded: bool
) -> None:
    settings = _settings(tmp_path)
    env = Environments(settings.state_dir)
    folder = tmp_path / ("private" if guarded else "workspace")
    folder.mkdir(exist_ok=True)
    if guarded:
        env.allow_for_thread("chat", str(folder), "read-write")
    tools = {t.__name__: t for t in build_coordinator_agent(settings, "chat").tools}
    path = folder / "plan.xlsx"
    name = str(path) if guarded else path.name
    book = Workbook()
    book.active["A1"] = 100
    book.save(path)
    base = hashlib.sha256(path.read_bytes()).hexdigest()
    tools["Read"](name)
    args = {
        "path": name,
        "blocks": [{"sheet": "Sheet", "at": "A1", "rows": [[90]]}],
        "overwrite": True,
    }
    book.active["A1"] = 120
    book.save(path)
    peer = path.read_bytes()
    if guarded:
        guard = _edit_guard(lambda _: path, list(tools.values()))
        request = SimpleNamespace(tool_call={"name": "WriteCells", "args": args, "id": "c"})
        refusal = guard.wrap_tool_call(request, lambda _: pytest.fail("stale call ran"))
        assert refusal.status == "error"
    else:
        with pytest.raises(ValueError, match="Read it again"):
            tools["WriteCells"](**args)
    assert path.read_bytes() == peer

    url = "/api/threads/chat/cell-drafts"
    query = {"path": name}
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        assert (
            client.post(url.replace("chat", "other") + "/review", params=query).status_code == 404
        )
        review = client.post(url + "/review", params=query).json()
        (draft,) = review["drafts"]
        assert draft["base"] == base
        assert {**query, **draft["arguments"]} == args
        assert "120" in review["workbook"]
        assert path.read_bytes() == peer
        apply = f"{url}/{draft['id']}/apply"

        book.active["B1"] = "later"
        book.save(path)
        current = path.read_bytes()
        assert client.post(apply, params={**query, "version": review["version"]}).status_code == 409
        assert path.read_bytes() == current
        fresh = client.post(url + "/review", params=query).json()
        assert fresh["drafts"] == [draft]
        assert "later" in fresh["workbook"]
        if guarded:
            env.allow_for_thread("chat", str(folder), "read")
            assert (
                client.post(apply, params={**query, "version": fresh["version"]}).status_code == 404
            )
            assert path.read_bytes() == current
            env.allow_for_thread("chat", str(folder), "read-write")
            # Force the guard's real save-to-copy path.
            monkeypatch.setattr(build, "losses", lambda *_: ["chart"])
            # Cached date formulas are datetime objects when openpyxl reopens them.
            monkeypatch.setattr(
                build,
                "_results",
                lambda *_: {"formula_results": {"Sheet!C1": datetime(2026, 1, 1)}},
            )
        accepted = client.post(apply, params={**query, "version": fresh["version"]})
        assert accepted.status_code == 200, accepted.text
        assert client.post(url + "/review", params=query).status_code == 404
        report = accepted.json()
        assert report["saved_as_copy"] is guarded
        saved = folder / report["path"]
        if guarded:
            assert report["formula_results"]["Sheet!C1"] == "2026-01-01T00:00:00"
            assert path.read_bytes() == current
        sheet = load_workbook(saved).active
        assert (sheet["A1"].value, sheet["B1"].value) == (90, "later")

    # The response was lost. An identical request after restart retrieves
    # the receipt even if the original has changed since then.
    book.active["A1"] = 200
    book.save(path)
    newer = path.read_bytes()
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        params = {**query, "version": fresh["version"]}
        assert client.post(apply, params=params).json() == report
        assert path.read_bytes() == newer
        assert not list(folder.glob("* (coscribe 2).xlsx"))
        assert client.post(apply, params={**query, "version": review["version"]}).status_code == 409
        assert client.post(apply.replace("chat", "other"), params=params).status_code == 404
        if guarded:
            env.allow_for_thread("chat", str(folder), "read")
            assert client.post(apply, params=params).status_code == 404


def test_scheduled_cell_recovery_keeps_only_currently_writable_run_folders(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coscribe.tools import SpreadsheetToolkit
    from coscribe.tools.bookkeeping.scheduled_tasks import ScheduledTriggerStore, create_trigger

    settings = _settings(tmp_path)
    extra = tmp_path / "reports"
    extra.mkdir()
    root = settings.workspace_root
    root.mkdir(exist_ok=True)
    envs = Environments(settings.state_dir)
    workspace = envs.create({"name": "Report", "folders": [str(root), str(extra)]}, {str(extra)})
    store = ScheduledTriggerStore(settings.state_dir)
    task = create_trigger(
        store, name="t", kind="manual", at="", prompt="p", environment=workspace["id"]
    )
    _, run, _ = store.start_run(task.trigger_id, "manual")
    file = extra / "plan.xlsx"
    Workbook().save(file)
    proposals = SpreadsheetToolkit.drafts(settings.state_dir, run.thread_id)
    proposals.keep(file, b"original", {"blocks": [{"sheet": "Sheet", "at": "A1", "rows": [[90]]}]})
    url = f"/api/threads/{run.thread_id}/cell-drafts"
    query = {"path": str(file)}
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        response = client.post(url + "/review", params=query)
        assert response.status_code == 200, response.text
        review = response.json()
        key = review["drafts"][0]["id"]
        applied = client.post(f"{url}/{key}/apply", params={**query, "version": review["version"]})
        assert applied.status_code == 200, applied.text
        assert load_workbook(file).active["A1"].value == 90
        proposals.keep(file, b"next", {"blocks": []})
        envs.drop_folders({str(extra)})
        assert client.post(url + "/review", params=query).status_code == 404

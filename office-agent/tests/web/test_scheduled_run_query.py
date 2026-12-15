"""Reading a parked PDF approval must preserve the existing public view and private state."""

from copy import deepcopy
from pathlib import Path
from unittest.mock import Mock

import pytest

from coscribe.tools import ScheduledTriggerStore
from coscribe.tools.office.pdf import PdfToolkit
from coscribe.workflows import RunState

from .helpers import FakeToolCallingChatModel, _client_lg
from .test_scheduled_pdf import _receipt, _start


@pytest.mark.parametrize("legacy", [False, True], ids=["bound", "before-pause-ids"])
def test_query_matches_the_parked_run_without_executing_a_tool(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, legacy: bool
) -> None:
    store = ScheduledTriggerStore(tmp_path / "state")
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        # Save the exact checkpoint that parked the run, before the owner stored its receipt.
        checkpoint = Mock(wraps=RunState.from_checkpoint)
        monkeypatch.setattr(RunState, "from_checkpoint", checkpoint)
        edit = Mock(side_effect=AssertionError("a query must not resume EditPdf"))
        monkeypatch.setattr(PdfToolkit, "modify_pdf", edit)
        tid, rid = _start(client, tmp_path / "workspace")
        snapshot = checkpoint.call_args.args[0]
        question = next(i.value for task in snapshot.tasks for i in task.interrupts)
        projected = RunState.from_checkpoint(snapshot)
        assert projected.status == "needs_approval"
        assert projected.waiting == question
        if legacy:
            proof = _receipt(tmp_path, (tid, rid))
            proof.pop("pause")
            store.record_evidence(tid, rid, pdf_insert=proof)

        path = store.root / f"{tid}.json"
        before = path.read_bytes()
        task = store.load(tid)
        assert task is not None
        run = task.find_run(rid)
        assert run is not None
        old = deepcopy(run.to_dict())
        waiting = next(s for s in reversed(old["steps"]) if s["status"] == "waiting")

        state = RunState.recorded(run)
        assert state.status == old["status"] == "needs_approval"
        assert state.waiting == waiting
        assert state.pdf_approval == old.get("pdf_approval")
        assert ("pdf_approval" in old) != legacy
        [listed] = client.get("/api/scheduled-tasks").json()
        assert listed["runs"] == [old]
        query = Mock(wraps=RunState.recorded)
        monkeypatch.setattr(RunState, "recorded", query)
        retry = client.post(f"/api/scheduled-tasks/{tid}/runs/{rid}/retry", json={})
        assert retry.status_code == 409
        query.assert_called()
        assert run.to_dict() == old
        assert path.read_bytes() == before
        edit.assert_not_called()

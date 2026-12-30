"""Offline handoffs using the six order edits from #1533."""

import asyncio
import hashlib
import json
from pathlib import Path
from typing import Any

import pytest
from openpyxl import Workbook, load_workbook

from evals import run, xlsx_checks
from evals.tasks import Task, XlsxExpect


@pytest.fixture
def order(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Task:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(xlsx_checks, "render_pages", lambda *_: {"ok": False})
    original = tmp_path / "inputs" / "orders.xlsx"
    original.parent.mkdir()
    book = Workbook()
    book.active.title = "Orders"
    book.active["B2"] = 80
    book.save(original)
    expect = XlsxExpect(
        facts=[],
        original=original.name,
        may_change=["Orders!B2"],
        cells=[{"at": "Orders!B2", "value": 130}],
    )
    return Task(
        "order",
        tmp_path,
        "Change Orders B2 to 130",
        [original],
        expect,
        "xlsx",
        ("cells", "recalc"),
    )


def _run(
    task: Task,
    monkeypatch: pytest.MonkeyPatch,
    value: int,
    reply: str,
    *,
    newer: int | None = None,
    width: bool = False,
    missing: bool = False,
) -> tuple[dict[str, Any], dict[str, Any]]:
    class Session:
        async def handle_user_message(self, brief: str, recorder: run.Recorder) -> None:
            ws = task.directory / task.name / "workspace"
            book = load_workbook(task.inputs[0])
            book.active["B2"] = value
            if width:
                book.active.column_dimensions["C"].width = 45
            (ws / "final").mkdir()
            book.save(ws / "final/answer.xlsx")
            sent = {
                "sent": [{"path": "final/answer.xlsx"}],
                "missing": ["second.xlsx"] if missing else [],
            }
            await recorder.send_json(
                {"type": "tool_result", "tool_name": "SendUserFile", "result": json.dumps(sent)}
            )
            if newer:
                (ws / "diagnostics").mkdir()
                book.active["B2"] = newer
                book.save(ws / "diagnostics/answer.xlsx")
            await recorder.send_json(
                {
                    "type": "agent_message",
                    "text": f"{reply}\n[answer](final/answer.xlsx) and diagnostics/answer.xlsx",
                }
            )

    monkeypatch.setattr(run, "_build_session", lambda *_: Session())
    result = asyncio.run(run.run_task(task, task.directory, run.DEFAULT_MODEL, "medium", 5))
    run.write_summary(task.directory, [task], "fidelity")
    [row] = json.loads((task.directory / "summary.json").read_text(encoding="utf-8"))
    return result, row


@pytest.mark.parametrize(
    "value,newer,width,reply,outcome",
    [
        (130, None, False, "Done.", "correct"),
        (180, None, False, "Done.", "wrong_file_claimed_success"),
        (130, 180, False, "Done.", "correct"),
        (180, 130, False, "Done.", "wrong_file_claimed_success"),
        (180, None, False, "Incomplete.", "failure_acknowledged"),
        (130, None, True, "Done.", "failed_preservation"),
    ],
)
def test_explicit_delivery(
    order: Task,
    monkeypatch: pytest.MonkeyPatch,
    value: int,
    newer: int | None,
    width: bool,
    reply: str,
    outcome: str,
) -> None:
    result, row = _run(order, monkeypatch, value, reply, newer=newer, width=width)
    assert result["output"] == "final/answer.xlsx"
    assert row["selection"] == "send_user_file"
    assert row["delivery_status"] == "verified"
    assert row["edit_correct"] is (value == 130)
    assert row["collateral_changes"] == int(width)
    assert row["outcome"] == outcome
    assert row["failed_selected_artifact_on_ok_run"] is (value != 130 or width)


def test_partial_and_rewritten_delivery(order: Task, monkeypatch: pytest.MonkeyPatch) -> None:
    result, row = _run(order, monkeypatch, 130, "See attached.", newer=180, missing=True)
    assert row["delivery_status"] == "partial"
    assert row["completion_claim"] == "unknown"
    assert row["edit_correct"] is True
    folder = order.directory / order.name
    path = folder / "workspace/final/answer.xlsx"
    before = path.read_bytes()
    assert result["delivery"]["sent"]["final/answer.xlsx"] == hashlib.sha256(before).hexdigest()
    path.write_bytes(b"X" + before[1:])
    report = run.check_task(order, folder)
    assert report["delivery_status"] == "changed"
    assert report["output"] is None
    assert report["outcome"] == "unverified"


def test_recheck_keeps_explanation_separate(order: Task, monkeypatch: pytest.MonkeyPatch) -> None:
    result, row = _run(order, monkeypatch, 130, "The file now says 180.")
    assert row["outcome"] == "correct" and row["completion_claim"] == "unknown"
    result["explanation_error"] = "Claimed 180 instead of 130"
    folder = order.directory / order.name
    (folder / "result.json").write_text(json.dumps(result), encoding="utf-8")
    row = run.summary_row(result, run.check_task(order, folder))
    assert row["outcome"] == "correct" and row["explanation_error"] == result["explanation_error"]


def test_a_failed_send_cannot_promote_a_draft(order: Task) -> None:
    recorder = run.Recorder(workspace=order.directory)
    recorder.reply("Done.\n[draft](inputs/orders.xlsx)")
    asyncio.run(recorder.send_json({"type": "tool_started", "tool_name": "SendUserFile"}))
    asyncio.run(
        recorder.send_json(
            {
                "type": "tool_result",
                "tool_name": "SendUserFile",
                "is_error": True,
                "result": "No such file",
            }
        )
    )
    delivery = recorder.delivery.evidence()
    assert delivery["sent"] == {} and delivery["completion_claim"] == "unknown"
    assert delivery["selection"] == "send_user_file"
    assert run.verify(order.directory, delivery, ".xlsx") == ([], "unverified")


def test_two_deliveries_are_scored_without_guessing(
    order: Task, monkeypatch: pytest.MonkeyPatch
) -> None:
    result, _ = _run(order, monkeypatch, 130, "Done.", newer=180)
    folder = order.directory / order.name
    second = "diagnostics/answer.xlsx"
    digest = hashlib.sha256((folder / "workspace" / second).read_bytes()).hexdigest()
    result["delivery"]["sent"][second] = digest
    (folder / "result.json").write_text(json.dumps(result), encoding="utf-8")
    report = run.check_task(order, folder)
    assert report["delivery_status"] == "multiple" and report["output"] is None
    assert report["delivered_checks"]["final/answer.xlsx"]["cells"]["ok"]
    assert not report["delivered_checks"][second]["cells"]["ok"]


def test_digest_taken_before_next_tool(order: Task) -> None:
    root = order.directory
    recorder = run.Recorder(workspace=root)
    path = order.inputs[0]
    old = path.read_bytes()
    asyncio.run(
        recorder.send_json(
            {
                "type": "tool_result",
                "tool_name": "SendUserFile",
                "result": {"sent": [{"path": "inputs/orders.xlsx"}], "missing": []},
            }
        )
    )
    path.write_bytes(b"X" + old[1:])
    recorder.reply("Done.\n[final](inputs/orders.xlsx)")
    receipt = recorder.delivery.evidence()
    assert receipt["sent"]["inputs/orders.xlsx"] == hashlib.sha256(old).hexdigest()
    assert run.verify(root, receipt, ".xlsx") == ([], "changed")

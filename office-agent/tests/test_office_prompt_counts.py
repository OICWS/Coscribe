"""Approval baselines for the same Office actions in Normal and Auto modes (#1106)."""

from pathlib import Path
from typing import Any, get_args

import pytest
from langchain_core.messages import AIMessage
from openpyxl import Workbook, load_workbook
from pptx import Presentation

from coscribe.conversation import wire
from coscribe.runtime_lg.audit import AuditLog

from .web.helpers import FakeToolCallingChatModel, _client_lg, _receive_until, _tool_call


def _office_call(name: str, **args: Any) -> AIMessage:
    call = _tool_call(name, "UseTool", {"name": name, "arguments": args})
    return AIMessage(content="", tool_calls=[call])


def _turn(ws: Any, prompt: str) -> list[tuple[str, str]]:
    ws.send_json({"type": "user_message", "text": prompt})
    prompts = []
    while (event := ws.receive_json())["type"] != "tasks_changed":
        assert event["type"] != "error", event
        if event["type"] == "tool_result":
            assert not event["is_error"], event
        if event["type"] == "approval_required":
            reason = event["asked_because"]
            assert reason and reason in get_args(wire.AskReason)
            prompts.append((event["tool_name"], reason))
            ws.send_json({"type": "approval_response", "id": event["id"], "approved": True})
    return prompts


@pytest.mark.parametrize("mode", ["manual", "auto"])
def test_office_prompt_counts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mode: str) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    book = Workbook()
    book.active.append(["Amount"])
    book.save(workspace / "budget.xlsx")
    model = FakeToolCallingChatModel(
        responses=[
            _office_call("WritePresentation", path="report.pptx", content="# Forecast\n- Draft"),
            AIMessage(content="Created."),
            _office_call(
                "EditSlideText", path="report.pptx", slide=1, find="Draft", replace="Final"
            ),
            AIMessage(content="Revised."),
            AIMessage(content="", tool_calls=[_tool_call("read", "Read", {"path": "budget.xlsx"})]),
            _office_call(
                "EditSpreadsheet",
                path="budget.xlsx",
                ops=[{"op": "freeze", "sheet": "Sheet", "at": "A2"}],
            ),
            AIMessage(content="Frozen."),
        ]
    )
    with _client_lg(tmp_path, monkeypatch, model, default_permission_mode=mode) as client:
        with client.websocket_connect("/ws/slides") as ws:
            _receive_until(ws, "history")
            slides = _turn(ws, "Make a one-slide forecast marked Draft.")
            slides += _turn(ws, "Replace Draft with Final.")
        with client.websocket_connect("/ws/sheet") as ws:
            _receive_until(ws, "history")
            sheet = _turn(ws, "Freeze the header in budget.xlsx.")

    assert [name for name, _ in slides] == (
        ["WritePresentation", "EditSlideText"] if mode == "manual" else []
    )
    assert [name for name, _ in sheet] == (["EditSpreadsheet"] if mode == "manual" else [])
    audit = AuditLog(tmp_path / "state")
    for thread, prompts in (("slides", slides), ("sheet", sheet)):
        entries = audit.for_thread(thread)
        assert [(e.tool_name, e.asked_because) for e in entries if e.reason == "human"] == prompts
    slide = Presentation(str(workspace / "report.pptx")).slides[0]
    assert any("Final" in shape.text for shape in slide.shapes if shape.has_text_frame)
    assert load_workbook(workspace / "budget.xlsx").active.freeze_panes == "A2"

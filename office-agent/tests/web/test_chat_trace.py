# ruff: noqa: E402
"""Web tests: a turn through the chat socket leaves its line in the turn record."""

import json
from pathlib import Path

import pytest

pytest.importorskip("langgraph", reason="needs the langgraph_spike extra installed")

from langchain_core.messages import AIMessage

from coscribe.conversation.turn_record import turns_path

from .helpers import (
    FakeToolCallingChatModel,
    _client_lg,
    _move_call,
    _receive_until,
    _tool_call,
)


def test_a_turn_with_a_tool_call_is_recorded_without_its_words(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    call = _tool_call("call_1", "Read", {"path": "missing-budget.txt"})
    fake_model = FakeToolCallingChatModel(
        responses=[
            AIMessage(content="", tool_calls=[call]),
            AIMessage(content="There is no such file."),
        ]
    )
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        with client.websocket_connect("/ws/t_trace") as ws:
            ws.receive_json()  # state
            ws.receive_json()  # history
            ws.send_json({"type": "user_message", "text": "what does the budget say"})
            _receive_until(ws, "tasks_changed")

    written = turns_path(tmp_path / "state").read_text(encoding="utf-8")
    [entry] = [json.loads(line) for line in written.splitlines()]
    assert entry["thread_id"] == "t_trace"
    assert entry["outcome"] == "completed"
    assert entry["notice"] is False
    assert entry["mode"] == "manual"
    assert entry["model_calls"] == 2
    assert entry["tools"]["Read"]["calls"] == 1
    assert "what does the budget say" not in written
    assert "There is no such file." not in written


def test_a_stopped_turn_is_recorded_as_stopped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    call = _tool_call("call_1", "Write", {"path": "note.txt", "content": "hi"})
    fake_model = FakeToolCallingChatModel(
        responses=[AIMessage(content="", tool_calls=[call]), AIMessage(content="done")]
    )
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        with client.websocket_connect("/ws/t_trace_stop") as ws:
            ws.receive_json()  # state
            ws.receive_json()  # history
            ws.send_json({"type": "user_message", "text": "write hi to note.txt"})
            assert ws.receive_json()["type"] == "approval_required"
            ws.send_json({"type": "stop"})
            _receive_until(ws, "tasks_changed")

    written = turns_path(tmp_path / "state").read_text(encoding="utf-8")
    [entry] = [json.loads(line) for line in written.splitlines()]
    assert entry["outcome"] == "stopped"


def test_a_command_that_runs_no_model_leaves_no_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_model = FakeToolCallingChatModel(responses=[AIMessage(content="unused")])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        with client.websocket_connect("/ws/t_trace_cmd") as ws:
            ws.receive_json()  # state
            ws.receive_json()  # history
            ws.send_json({"type": "user_message", "text": "/plan"})
            assert ws.receive_json()["type"] == "state"

    assert not turns_path(tmp_path / "state").exists()


def test_a_stopped_turn_is_exported_as_a_file_without_its_words(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    call = _tool_call("call_1", "Write", {"path": "note.txt", "content": "hi"})
    fake_model = FakeToolCallingChatModel(
        responses=[AIMessage(content="", tool_calls=[call]), AIMessage(content="done")]
    )
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        with client.websocket_connect("/ws/t_trace_export") as ws:
            ws.receive_json()  # state
            ws.receive_json()  # history
            ws.send_json({"type": "user_message", "text": "write the quarterly secret to note.txt"})
            assert ws.receive_json()["type"] == "approval_required"
            ws.send_json({"type": "stop"})
            _receive_until(ws, "tasks_changed")

        [turn] = client.get("/api/threads/t_trace_export/failed-turns").json()["turns"]
        started = turn["turn"]["started"]
        saved = client.post(
            "/api/threads/t_trace_export/failed-turns/export",
            json={"started": started, "asked": "Write a short note", "went_wrong": "I stopped it"},
        )
        gone = client.post(
            "/api/threads/t_trace_export/failed-turns/export", json={"started": "2000-01-01"}
        )
        other = client.get("/api/threads/t_other/failed-turns").json()

    assert turn["turn"]["outcome"] == "stopped" and turn["asked"] == ""
    assert saved.status_code == 200
    assert saved.headers["content-disposition"].startswith('attachment; filename="failed-turn-')
    exported = saved.json()
    assert exported["turn"]["started"] == started
    assert (exported["asked"], exported["went_wrong"]) == ("Write a short note", "I stopped it")
    assert "quarterly secret" not in saved.text and "t_trace_export" not in saved.text
    assert gone.status_code == 404
    assert other == {"turns": []}


def test_turn_times_only_the_handed_off_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    report = "regional-chart-review.txt"
    calls = [
        _tool_call("a", "Write", {"path": "draft.txt", "content": "data"}),
        _tool_call("b", "Write", {"path": "__tmp_embedded.csv", "content": "scratch"}),
        _tool_call("c", "ViewImage", {"path": "missing.png"}),
        _move_call("move", "draft.txt", report),
        _tool_call("d", "SendUserFile", {"paths": [report]}),
    ]
    model = FakeToolCallingChatModel(
        responses=[AIMessage(content="", tool_calls=[call]) for call in calls]
        + [AIMessage(content="done")]
    )
    with _client_lg(tmp_path, monkeypatch, model) as client:
        with client.websocket_connect("/ws/t_times") as ws:
            ws.receive_json()
            ws.receive_json()
            ws.send_json({"type": "user_message", "text": "make the report"})
            for _ in range(3):
                approval = _receive_until(ws, "approval_required")[-1]
                ws.send_json({"type": "approval_response", "id": approval["id"], "approved": True})
            _receive_until(ws, "tasks_changed")
    line = json.loads(turns_path(tmp_path / "state").read_text(encoding="utf-8"))
    [file] = line["delivered"]
    assert file["first_write"] <= file["last_change"] <= line["final_reply"] <= line["seconds"]
    assert file["after"] == {"checks": 0, "renders": 0, "image_views": 1, "commands": 0}
    assert report not in json.dumps(line)


def test_repeated_check_in_one_turn_gives_the_model_the_earlier_check_time(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from langchain_core.messages import ToolMessage

    from tests.test_page_check import _pdf

    workspace = tmp_path / "workspace"
    workspace.mkdir()
    packet = _pdf(workspace / "shipping-packet.pdf", [[], [], []])
    model = FakeToolCallingChatModel(
        responses=[
            AIMessage(
                content="", tool_calls=[_tool_call(key, "CheckDocument", {"path": packet.name})]
            )
            for key in ("initial", "repeat")
        ]
        + [AIMessage(content="checked")]
    )
    with _client_lg(tmp_path, monkeypatch, model) as client:
        with client.websocket_connect("/ws/t_repeat") as ws:
            _receive_until(ws, "history")
            ws.send_json({"type": "user_message", "text": "check the PDF twice"})
            _receive_until(ws, "tasks_changed")
    first, second = [m for m in model.received[-1] if isinstance(m, ToolMessage)]
    assert "unchanged since your check at " not in first.content
    assert "unchanged since your check at " in json.loads(second.content)["reuse_note"]

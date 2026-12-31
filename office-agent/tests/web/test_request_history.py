"""Request ownership across the same WebSocket actions the chat uses."""

from pathlib import Path

import pytest
from langchain_core.messages import AIMessage

from .helpers import FakeToolCallingChatModel, _client_lg, _receive_until, _tool_call


def test_repeated_call_after_rewind_runs_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coscribe.tools import files

    count = 0
    publish = files.publish_text

    def counted(*args, **kwargs):
        nonlocal count
        count += 1
        return publish(*args, **kwargs)

    monkeypatch.setattr(files, "publish_text", counted)
    model = FakeToolCallingChatModel(
        responses=[
            message
            for i in range(2)
            for message in (
                AIMessage(
                    content="", tool_calls=[_tool_call(f"read_{i}", "Read", {"path": "note.txt"})]
                ),
                AIMessage(
                    content="",
                    tool_calls=[
                        _tool_call("call_1", "Write", {"path": "note.txt", "content": "hi"})
                    ],
                ),
                AIMessage(content="done"),
            )
        ]
    )
    note = tmp_path / "workspace" / "note.txt"
    with _client_lg(tmp_path, monkeypatch, model) as client:
        note.parent.mkdir(exist_ok=True)
        note.write_bytes(b"old")
        with client.websocket_connect("/ws/receipt?identity=1") as ws:
            _receive_until(ws, "history")
            for key in ("first", "second"):
                ws.send_json({"type": "user_message", "text": "write hi", "request_id": key})
                events = _receive_until(ws, "approval_required")
                ws.send_json(
                    {"type": "approval_response", "id": events[-1]["id"], "approved": True}
                )
                events.extend(_receive_until(ws, "tasks_changed"))
                assert note.is_file() and note.read_bytes() == b"hi"
                if key == "first":
                    saved = next(e for e in events if e["type"] == "message_saved")
                    ws.send_json(
                        {
                            "type": "rewind_message",
                            "view_id": saved["view_id"],
                            "message_id": saved["message_id"],
                        }
                    )
                    assert ws.receive_json()["type"] == "rewound"
                    note.write_bytes(b"old")

    assert count == 2


def test_restart_uses_parked_owner(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from coscribe.conversation import ChatSessionLG
    from coscribe.file_history import current_request
    from coscribe.runtime import ToolMetadata
    from coscribe.tools import files

    seen = []
    reply_ids = []
    claim = ToolMetadata.claim_effect

    def capture_claim(*args, **kwargs):
        reply_ids.append(kwargs["reply_id"])
        return claim(*args, **kwargs)

    monkeypatch.setattr(ToolMetadata, "claim_effect", capture_claim)
    start = ChatSessionLG._run_model_turn
    publish = files.publish_text

    def capture_start(*args, **kwargs):
        seen.append(current_request.get())
        return start(*args, **kwargs)

    def capture_write(*args, **kwargs):
        seen.append(current_request.get())
        return publish(*args, **kwargs)

    monkeypatch.setattr(ChatSessionLG, "_run_model_turn", capture_start)
    monkeypatch.setattr(files, "publish_text", capture_write)
    model = FakeToolCallingChatModel(
        responses=[
            AIMessage(content="first"),
            AIMessage(content="second"),
            AIMessage(content="summary"),
            AIMessage(
                content="",
                id="parked-reply",
                tool_calls=[_tool_call("call", "Write", {"path": "note.txt", "content": "hi"})],
            ),
            AIMessage(content="done"),
        ]
    )
    with _client_lg(tmp_path, monkeypatch, model) as client:
        (tmp_path / "state" / "paused.title").write_text("Example", encoding="utf-8")
        with client.websocket_connect("/ws/paused") as ws:
            _receive_until(ws, "history")
            for text in ("first", "second"):
                ws.send_json({"type": "user_message", "text": text})
                _receive_until(ws, "tasks_changed")
            ws.send_json({"type": "user_message", "text": "/compact"})
            _receive_until(ws, "compacted")
            assert len(seen) == 2
            earlier = set(seen)
            seen.clear()
            ws.send_json({"type": "user_message", "text": "write hi"})
            _receive_until(ws, "approval_required")
    with _client_lg(tmp_path, monkeypatch, model) as client:
        with client.websocket_connect("/ws/paused") as ws:
            approval = _receive_until(ws, "approval_required")[-1]
            ws.send_json({"type": "approval_response", "id": approval["id"], "approved": True})
            _receive_until(ws, "tasks_changed")
    assert reply_ids == ["parked-reply"]
    assert len(seen) == 2 and seen[0] is not None and seen[0] == seen[1]
    assert seen[0].chat == "paused" and seen[0] not in earlier
    assert (tmp_path / "workspace" / "note.txt").read_bytes() == b"hi"


def test_later_reply_has_its_own_receipt(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from coscribe.tools import files

    note = tmp_path / "workspace" / "note.txt"
    saved = []
    publish = files.publish_text

    def record(*args, **kwargs):
        result = publish(*args, **kwargs)
        saved.append(note.read_text(encoding="utf-8"))
        return result

    monkeypatch.setattr(files, "publish_text", record)
    replies = []
    for i, text in enumerate(("blue", "green", "blue")):
        read = _tool_call(f"read_{i}", "Read", {"path": "note.txt"})
        write = _tool_call(text, "Write", {"path": "note.txt", "content": text})
        replies.extend([AIMessage("", tool_calls=[read]), AIMessage("", tool_calls=[write])])
    model = FakeToolCallingChatModel(responses=[*replies, AIMessage("done")])
    with _client_lg(tmp_path, monkeypatch, model) as client:
        note.parent.mkdir(exist_ok=True)
        note.write_bytes(b"draft")
        with client.websocket_connect("/ws/colors") as ws:
            _receive_until(ws, "history")
            ws.send_json({"type": "user_message", "text": "Apply the three revisions."})
            while True:
                event = ws.receive_json()
                if event["type"] == "approval_required":
                    ws.send_json({"type": "approval_response", "id": event["id"], "approved": True})
                assert event["type"] != "error"
                if event["type"] == "tasks_changed":
                    break
    assert saved == ["blue", "green", "blue"]
    assert note.read_bytes() == b"blue"

# ruff: noqa: E402
"""A chat opening during the first workspace choice must use that folder from its first turn."""

from pathlib import Path
from threading import Event
from typing import Any

import pytest

pytest.importorskip("langgraph", reason="needs the langgraph_spike extra installed")

from langchain_core.messages import AIMessage

from coscribe.tools.bookkeeping.conversations import MessagingStore
from coscribe.web import app as web_app

from .helpers import FakeToolCallingChatModel, _client_lg, _receive_until, _tool_call, _write_call


def test_first_workspace_chosen_during_session_build(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    chosen = (tmp_path / "chosen").resolve()
    started, release = Event(), Event()
    original = web_app.ChatSessionLG

    def delayed(**kwargs: Any) -> Any:
        started.set()
        assert release.wait(10)
        return original(**kwargs)

    monkeypatch.setattr(web_app, "ChatSessionLG", delayed)
    model = FakeToolCallingChatModel(
        responses=[
            AIMessage(content="", tool_calls=[_write_call("write", "note.txt")]),
            AIMessage(content="done"),
        ]
    )
    with _client_lg(tmp_path, monkeypatch, model, default_permission_mode="manual") as client:
        with client.websocket_connect("/ws/first") as ws:
            try:
                assert started.wait(10)
                choice = client.post("/api/workspace/first", json={"folder": str(chosen)})
                assert choice.status_code == 200
            finally:
                release.set()
            state = ws.receive_json()
            assert ws.receive_json()["type"] == "history"
            assert state["workspace_root"] == str(chosen)
            assert state["workspace_explicit"] is True
            assert state["folders"] == [str(chosen)]

            ws.send_json({"type": "user_message", "text": "write hi to note.txt"})
            approval = ws.receive_json()
            assert approval["type"] == "approval_required"
            assert approval["tool_name"] == "Write"
            assert approval["arguments"] == {"path": "note.txt", "content": "hi"}
            ws.send_json({"type": "approval_response", "id": approval["id"], "approved": True})
            _receive_until(ws, "tasks_changed")

        assert (chosen / "note.txt").read_bytes() == b"hi"
        assert not (tmp_path / "workspace" / "note.txt").exists()
        with client.websocket_connect("/ws/first") as again:
            assert again.receive_json()["folders"] == [str(chosen)]
            assert again.receive_json()["type"] == "history"
            uploaded = client.post(
                "/api/upload",
                data={"thread_id": "first"},
                files={"file": ("brief.txt", b"brief", "text/plain")},
            )
            assert uploaded.status_code == 200
            path = uploaded.json()["path"]
            assert (chosen / path).read_bytes() == b"brief"
            assert not (tmp_path / "workspace" / path).exists()


def test_only_the_published_session_delivers_the_inbox(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    chosen = (tmp_path / "chosen").resolve()
    initial, selected, release_initial, release_selected = Event(), Event(), Event(), Event()
    original = web_app.ChatSessionLG
    inbox = MessagingStore(tmp_path / "state")
    model = FakeToolCallingChatModel(responses=[AIMessage(content="Ready.")])
    with _client_lg(tmp_path, monkeypatch, model, default_permission_mode="manual") as client:
        with client.websocket_connect("/ws/sender") as sender:
            _receive_until(sender, "history")
            sender.send_json({"type": "user_message", "text": "Hello."})
            _receive_until(sender, "tasks_changed")
            # A fork has a real checkpoint but no open session to receive the message yet.
            fork = client.post("/api/threads/sender/fork", json={"title": "Receiver"})
            target = fork.json()["thread_id"]

            def delayed(**kwargs: Any) -> Any:
                if kwargs["thread_id"] == target:
                    if kwargs["workspace_explicit"]:
                        selected.set()
                        assert release_selected.wait(15)
                    else:
                        initial.set()
                        assert release_initial.wait(15)
                return original(**kwargs)

            monkeypatch.setattr(web_app, "ChatSessionLG", delayed)
            body = {"conversation_id": target, "text": "The totals are in column F."}
            call = _tool_call("notify", "SendToConversation", body)
            model.responses.extend(
                [
                    AIMessage(content="", tool_calls=[call]),
                    AIMessage(content="Sent."),
                    AIMessage(content="Received."),
                ]
            )
            with client.websocket_connect(f"/ws/{target}") as receiver:
                try:
                    assert initial.wait(10)
                    choice = client.post("/api/workspace/first", json={"folder": str(chosen)})
                    assert choice.status_code == 200
                    release_initial.set()
                    assert selected.wait(10)
                    sender.send_json({"type": "user_message", "text": "Notify the other chat."})
                    approval = _receive_until(sender, "approval_required")[-1]
                    assert approval["tool_name"] == "SendToConversation"
                    assert approval["arguments"] == body
                    sender.send_json(
                        {"type": "approval_response", "id": approval["id"], "approved": True}
                    )
                    sent = _receive_until(sender, "tasks_changed")
                    result = next(m for m in sent if m["type"] == "tool_result")
                    assert result["result"]["sent"] is True
                    assert inbox.pending(target) == 1
                finally:
                    release_initial.set()
                    release_selected.set()
                assert receiver.receive_json()["folders"] == [str(chosen)]
                assert receiver.receive_json()["type"] == "history"
                messages = _receive_until(receiver, "tasks_changed")
                started = [m["text"] for m in messages if m["type"] == "turn_started"]
                assert len(started) == 1 and body["text"] in started[0]
                assert inbox.pending(target) == 0
                assert len(model.received) == 4

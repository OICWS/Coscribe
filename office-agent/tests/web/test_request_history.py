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
    from ..test_file_history import rows

    assert count == 2
    first, second = rows(tmp_path / "state")
    assert first[0] == second[0] == "receipt" and first[1] != second[1]
    assert first[-1] == second[-1] == b"old"
    assert first[-2] == "kept, not proven" and second[-2] == "conflict"


@pytest.mark.parametrize("automatic", [True, False])
def test_restart_uses_parked_owner(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, automatic: bool
) -> None:
    from coscribe.conversation import ChatSessionLG
    from coscribe.file_history import current_request
    from coscribe.runtime import ToolMetadata
    from coscribe.tools import files

    if automatic:
        from .helpers import _FakeContextWindowClient

        monkeypatch.setattr(_FakeContextWindowClient, "get_context_window", lambda *_: 16000)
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
            AIMessage(content="x" * 80000 if automatic else "second"),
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
            if not automatic:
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
    if automatic:
        assert "## Requests" in str(model.received[2])
        assert "summary" in str(model.received[3])
    assert reply_ids == ["parked-reply"]
    assert len(seen) == 2 and seen[0] is not None and seen[0] == seen[1]
    assert seen[0].chat == "paused" and seen[0] not in earlier
    assert seen[0].generation and seen[0].generation == seen[1].generation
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


def test_delete_chat_keeps_user_files_and_other_chats(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import sqlite3

    from coscribe import file_history

    model = FakeToolCallingChatModel(responses=[AIMessage(content="ok"), AIMessage(content="ok")])
    root = tmp_path / "state"
    with _client_lg(tmp_path, monkeypatch, model) as client:
        with client.websocket_connect("/ws/other") as ws:
            _receive_until(ws, "history")
            ws.send_json({"type": "user_message", "text": "hello"})
            _receive_until(ws, "tasks_changed")
        with client.websocket_connect("/ws/deletecopy") as ws:
            _receive_until(ws, "history")
            ws.send_json({"type": "user_message", "text": "hello"})
            _receive_until(ws, "tasks_changed")
        for chat in ("deletecopy", "other"):
            owner = file_history.FileRequest(
                root, chat, "r1", file_history.chat_cleanup.generation(root, chat)
            )
            target, draft = tmp_path / chat, tmp_path / "stage"
            target.write_bytes(b"original")
            draft.write_bytes(b"changed")
            with owner.bind(), file_history.publication(target, draft):
                draft.replace(target)
            file_history.finish(owner)
        assert client.get("/api/storage/file_history/size").json()["size"] == 16
        places = client.get("/api/storage").json()["places"]
        copies = next(p for p in places if p["id"] == "file_history")
        assert copies["group"] == "clear" and copies["folder"] is None
        with sqlite3.connect(root / "file-history" / "file-history.sqlite") as db:
            db.execute("UPDATE saves SET status='restore' WHERE chat='deletecopy'")
        blocked = client.delete("/api/threads/deletecopy")
        assert blocked.status_code == 409 and "deletecopy" in blocked.json()["error"]
        assert file_history.usage(root) == 16
        with sqlite3.connect(root / "file-history" / "file-history.sqlite") as db:
            db.execute("UPDATE saves SET status='kept, not proven' WHERE chat='deletecopy'")
        assert client.delete("/api/threads/deletecopy").status_code == 200
        assert file_history.usage(root) == 8
        assert (tmp_path / "deletecopy").read_bytes() == b"changed"
        assert (tmp_path / "other").read_bytes() == b"changed"


def test_low_disk_write_reports_missing_history(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coscribe import file_history

    monkeypatch.setattr(file_history, "free", lambda root: 1024**3)
    model = FakeToolCallingChatModel(
        responses=[
            AIMessage(
                content="",
                tool_calls=[_tool_call("c", "Write", {"path": "n.txt", "content": "hi"})],
            ),
            AIMessage(content="done"),
        ]
    )
    with _client_lg(tmp_path, monkeypatch, model) as client:
        with client.websocket_connect("/ws/full") as ws:
            _receive_until(ws, "history")
            ws.send_json({"type": "user_message", "text": "write hi"})
            approval = _receive_until(ws, "approval_required")[-1]
            ws.send_json({"type": "approval_response", "id": approval["id"], "approved": True})
            events = _receive_until(ws, "tasks_changed")
    assert (tmp_path / "workspace" / "n.txt").read_bytes() == b"hi"
    result = next(e for e in events if e["type"] == "tool_result")
    assert "File history may be incomplete" in str(result)
    notice = result["result"]["file_history"]
    assert "Not covered" in notice and "n.txt" in notice and "space" in notice
    assert "未覆盖" in str(result) and not file_history.exists(tmp_path / "state")


@pytest.mark.parametrize("phase", ["effects", "history", "retention", "sidecars", "after_history"])
def test_interrupted_chat_cleanup_retries_after_restart(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, phase: str
) -> None:
    from coscribe import file_history
    from coscribe.runtime import ToolMetadata

    from ..test_file_history import rows, save

    root = tmp_path / "state"
    target = tmp_path / "note.txt"
    target.write_bytes(b"prior")
    model = FakeToolCallingChatModel(responses=[AIMessage(content="ok")])

    def fail(*args):
        raise OSError("synthetic storage failure")

    with _client_lg(tmp_path, monkeypatch, model) as client:
        with client.websocket_connect("/ws/clean") as ws:
            _receive_until(ws, "history")
            ws.send_json({"type": "user_message", "text": "hello"})
            _receive_until(ws, "tasks_changed")
        owner = file_history.FileRequest(
            root, "clean", "one", file_history.chat_cleanup.generation(root, "clean")
        )
        with owner.bind():
            effect = ToolMetadata(risk_category="WRITE_LOCAL").claim_effect(
                root, "child", "call", "Write", {"content": "changed"}
            )
            effect.complete("synthetic receipt")
        save(owner, target, b"changed")
        file_history.finish(owner)
        file_history.retain(owner)
        try:
            assert client.delete("/api/threads/clean").status_code == 409
        finally:
            file_history.release(owner)
        with monkeypatch.context() as fault:
            if phase == "retention":
                from coscribe.conversation import ArtifactRegistry

                fault.setattr(ArtifactRegistry, "complete_retention", fail)
            elif phase == "sidecars":
                from coscribe.web.thread_files import ThreadFiles

                fault.setattr(ThreadFiles, "delete", fail)
            elif phase == "after_history":
                from coscribe.chat_cleanup import Receipt

                advance = Receipt.advance

                def interrupt(self, db, step, *, done=False):
                    if done:
                        fail()
                    advance(self, db, step)

                fault.setattr(Receipt, "advance", interrupt)
            elif phase == "effects":
                fault.setattr(ToolMetadata, "delete_effects", fail)
            else:
                fault.setattr(file_history, "delete", fail)
            assert client.delete("/api/threads/clean").status_code == 503
        if phase != "after_history":
            assert rows(root)[0][-1] == b"prior"
        [listed] = client.get("/api/threads").json()
        assert listed["thread_id"] == "clean" and "Retry Delete" in listed["preview"]
        with pytest.raises(ValueError, match="deletion"):
            file_history.retain(owner)
        with file_history.track("Write") as coverage:
            save(owner, target, b"changed")
        assert coverage.omissions and not coverage.rows
    for _ in range(2):
        with _client_lg(tmp_path, monkeypatch, model) as client:
            assert not client.get("/api/threads").json()
            assert not file_history.pending_deletions(root)
            assert not rows(root)
            assert "synthetic receipt" not in ToolMetadata.recorded_replies(root)
            assert target.read_bytes() == b"changed"


def test_reconnected_duplicate_and_fork_count_actual_writes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coscribe import file_history
    from coscribe.tools import files

    owners = []
    publish = files.publish_text

    def count(*args, **kwargs):
        owners.append(file_history.current_request.get())
        return publish(*args, **kwargs)

    monkeypatch.setattr(files, "publish_text", count)
    model = FakeToolCallingChatModel(
        responses=[
            msg
            for _ in range(2)
            for msg in (
                AIMessage(
                    content="",
                    tool_calls=[
                        _tool_call("same", "Write", {"path": "again.txt", "content": "hi"})
                    ],
                ),
                AIMessage(content="done"),
            )
        ]
    )
    frame = {"type": "user_message", "request_id": "one", "text": "write hi"}
    target = tmp_path / "workspace" / "again.txt"
    with _client_lg(tmp_path, monkeypatch, model) as client:
        path = "/ws/original?identity=1"
        for index in range(2):
            with client.websocket_connect(path) as ws:
                _receive_until(ws, "history")
                ws.send_json(frame)
                approval = _receive_until(ws, "approval_required")[-1]
                ws.send_json({"type": "approval_response", "id": approval["id"], "approved": True})
                _receive_until(ws, "tasks_changed")
            assert target.read_bytes() == b"hi"
            assert len(owners) == index + 1
            with client.websocket_connect(path) as ws:
                _receive_until(ws, "history")
                ws.send_json(frame)
                assert "one" in _receive_until(ws, "history")[-1]["saved_requests"]
            assert len(owners) == index + 1
            if index == 0:
                fork = client.post("/api/threads/original/fork", json={"title": "Copy"}).json()[
                    "thread_id"
                ]
                path = f"/ws/{fork}?identity=1"
                target.unlink()
    assert [entry.chat for entry in owners] == ["original", fork]
    assert owners[0].key != owners[1].key


def test_deferred_excel_dispatch_records_the_actual_writer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from ..test_file_history import rows
    from ..test_office_revision_checks import _cells

    args = {"name": "WriteCells", "arguments": {"path": "book.xlsx", "blocks": _cells(5)}}
    model = FakeToolCallingChatModel(
        responses=[
            AIMessage(
                content="", tool_calls=[_tool_call("search", "ToolSearch", {"query": "WriteCells"})]
            ),
            AIMessage(content="", tool_calls=[_tool_call("save", "UseTool", args)]),
            AIMessage(content="done"),
        ]
    )
    with _client_lg(tmp_path, monkeypatch, model) as client:
        with client.websocket_connect("/ws/deferred") as ws:
            _receive_until(ws, "history")
            ws.send_json({"type": "user_message", "text": "write 5"})
            while True:
                event = ws.receive_json()
                if event["type"] in {"approval_required", "tasks_changed", "error"}:
                    break
            assert event["type"] == "approval_required"
            ws.send_json({"type": "approval_response", "id": event["id"], "approved": True})
            _receive_until(ws, "tasks_changed")
    [record] = rows(tmp_path / "state")
    import sqlite3

    with sqlite3.connect(tmp_path / "state" / "file-history" / "file-history.sqlite") as db:
        assert db.execute("SELECT writer,tool_outcome FROM saves").fetchall() == [
            ("WriteCells", "success")
        ]
    assert record[0] == "deferred" and Path(record[2]).name == "book.xlsx"
    assert record[4] == record[5] and record[3] is None


def test_unresolved_save_admitted_before_delete_marker_keeps_checkpoint(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import sqlite3

    from coscribe import file_history

    from ..test_file_history import rows, save

    state = tmp_path / "state"
    target = tmp_path / "note"
    target.write_bytes(b"prior")
    begin = file_history.begin_delete

    def handoff(*args):
        save(owner, target, b"changed")
        with sqlite3.connect(state / "file-history" / "file-history.sqlite") as db:
            db.execute("UPDATE saves SET status='prepared',actual=NULL")
        return begin(*args)

    model = FakeToolCallingChatModel(
        responses=[AIMessage(content="ok"), AIMessage(content="still here")]
    )
    with _client_lg(tmp_path, monkeypatch, model) as client:
        with client.websocket_connect("/ws/handoff") as ws:
            _receive_until(ws, "history")
            ws.send_json({"type": "user_message", "text": "hello"})
            _receive_until(ws, "tasks_changed")
        owner = file_history.FileRequest(
            state, "handoff", "one", file_history.chat_cleanup.generation(state, "handoff")
        )
        monkeypatch.setattr(file_history, "begin_delete", handoff)
        assert client.delete("/api/threads/handoff").status_code == 409
        [chat] = client.get("/api/threads").json()
        assert chat["thread_id"] == "handoff" and chat["message_count"] > 0
        assert "handoff" not in file_history.pending_deletions(state)
        assert "Deletion incomplete" not in chat["preview"]
        with client.websocket_connect("/ws/handoff") as ws:
            _receive_until(ws, "history")
            ws.send_json({"type": "user_message", "text": "continue"})
            events = _receive_until(ws, "tasks_changed")
            assert any(e["type"] == "agent_message" and e["text"] == "still here" for e in events)
        assert rows(state)[0][5:] == (None, "prepared", b"prior")


def test_retained_artifact_survives_effect_cleanup_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coscribe.runtime import ToolMetadata

    from .test_artifacts import _made

    model = FakeToolCallingChatModel(responses=[_made("note.html"), AIMessage(content="done")])

    def fail(*args):
        raise OSError("synthetic receipt failure")

    with _client_lg(tmp_path, monkeypatch, model) as client:
        with client.websocket_connect("/ws/keep") as ws:
            _receive_until(ws, "history")
            ws.send_json({"type": "user_message", "text": "make a note"})
            approval = _receive_until(ws, "approval_required")[-1]
            ws.send_json({"type": "approval_response", "id": approval["id"], "approved": True})
            _receive_until(ws, "tasks_changed")
        [artifact] = client.get("/api/artifacts").json()
        with monkeypatch.context() as fault:
            fault.setattr(ToolMetadata, "delete_effects", fail)
            assert client.delete("/api/threads/keep").status_code == 503
    with _client_lg(tmp_path, monkeypatch, model) as client:
        assert not client.get("/api/threads").json()
        assert client.delete("/api/threads/keep").status_code == 404
        reopened = client.post(f"/api/artifacts/{artifact['id']}/open").json()
        assert reopened["thread_id"] != "keep" and reopened["path"] == "note.html"
        assert (tmp_path / "workspace" / "note.html").read_bytes() == b"x"


def test_cleanup_started_without_checkpoint_retries_without_inventing_chat(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coscribe import file_history
    from coscribe.runtime import ToolMetadata

    def fail(*args):
        raise OSError("synthetic receipt cleanup failure")

    model = FakeToolCallingChatModel(responses=[])
    root = tmp_path / "state"
    path = "/api/threads/absent"
    with _client_lg(tmp_path, monkeypatch, model) as client:
        with monkeypatch.context() as fault:
            fault.setattr(ToolMetadata, "delete_effects", fail)
            assert client.delete(path).status_code == 404
        assert not file_history.pending_deletions(root)
    with _client_lg(tmp_path, monkeypatch, model) as client:
        assert client.delete(path).status_code == 404
        assert not file_history.pending_deletions(root)
        assert not client.get("/api/threads").json()


def test_failed_checkpoint_delete_leaves_the_same_chat_usable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coscribe import file_history
    from coscribe.runtime_lg.chat_store import ChatSaver

    state = tmp_path / "state"
    model = FakeToolCallingChatModel(responses=[AIMessage("first"), AIMessage("second")])

    def fail_before_commit(self, thread, *args):
        assert file_history.closing_chat(state, thread)
        raise OSError("synthetic checkpoint failure")

    with _client_lg(tmp_path, monkeypatch, model) as client:
        with client.websocket_connect("/ws/intact") as ws:
            _receive_until(ws, "history")
            ws.send_json({"type": "user_message", "text": "hello"})
            _receive_until(ws, "tasks_changed")
        with monkeypatch.context() as fault:
            fault.setattr(ChatSaver, "_delete", fail_before_commit)
            assert client.delete("/api/threads/intact").status_code == 503
        assert not file_history.pending_deletions(state)

    with _client_lg(tmp_path, monkeypatch, model) as client:
        assert not file_history.pending_deletions(state)
        with client.websocket_connect("/ws/intact") as ws:
            assert _receive_until(ws, "history")[-1]["entries"][0]["text"] == "hello"
            ws.send_json({"type": "user_message", "text": "continue"})
            events = _receive_until(ws, "tasks_changed")
            assert any(e.get("text") == "second" for e in events)


@pytest.mark.parametrize("rule", ["deny", "ask"])
def test_history_does_not_carry_a_read_decision_between_turns(tmp_path, monkeypatch, rule):
    import json

    from coscribe.conversation import WorkspaceFolders

    from ..test_file_history import rows
    from .test_read_rules import _calls, _say

    model = FakeToolCallingChatModel(
        responses=[
            _calls(("Write", {"path": "note.txt", "content": "one"})),
            AIMessage(content="done"),
            _calls(("Edit", {"path": "note.txt", "old_text": "one", "new_text": "two"})),
            AIMessage(content="done"),
        ]
    )
    root = tmp_path / "workspace"
    with (
        _client_lg(tmp_path, monkeypatch, model) as client,
        client.websocket_connect("/ws/t1") as ws,
    ):
        _receive_until(ws, "history")
        _say(ws, "write", answer=True)
        before = rows(tmp_path / "state")
        assert len(before) == 1
        cfg = root / ".coscribe"
        cfg.mkdir(exist_ok=True)
        (cfg / "settings.json").write_text(
            json.dumps({"permissions": {rule: ["Read(note.txt)"]}}), encoding="utf-8"
        )
        WorkspaceFolders(tmp_path / "state").accept(root)
        results, asked = _say(ws, "edit")
        assert bool(asked) == (rule == "ask")
        if rule == "deny":
            assert "deny" in str(results)
        assert (root / "note.txt").read_text(encoding="utf-8") == "one"
        assert rows(tmp_path / "state") == before


@pytest.mark.parametrize(
    ("phase", "status"),
    [
        ("prepared", "not changed"),
        ("replaced", "kept, not proven"),
        ("later", "conflict"),
        ("missing", "uncertain"),
        ("unreadable", "uncertain"),
        ("no scope", "uncertain"),
    ],
)
def test_restart_settles_interrupted_save_before_chat_deletion(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, phase: str, status: str
) -> None:
    import hashlib
    import sqlite3
    import subprocess
    import sys

    from coscribe import file_history
    from coscribe.web.thread_files import ThreadFiles

    from ..test_file_history import rows

    state = tmp_path / "state"
    model = FakeToolCallingChatModel(responses=[AIMessage(content="ok")])
    with _client_lg(tmp_path, monkeypatch, model) as client:
        with client.websocket_connect("/ws/restart") as ws:
            _receive_until(ws, "history")
            ws.send_json({"type": "user_message", "text": "hello"})
            _receive_until(ws, "tasks_changed")
    target = tmp_path / "workspace" / "note.txt"
    target.write_bytes(b"original")
    script = """
import os, sys
from pathlib import Path
from coscribe import file_history
from coscribe.state_files import replace_with_retry
state, path = map(Path, sys.argv[1:3])
draft = path.with_suffix(".tmp")
draft.write_bytes(b"new")
generation = file_history.chat_cleanup.generation(state, "restart")
owner = file_history.FileRequest(state, "restart", "one", generation)
with owner.bind(), file_history.publication(path, draft):
    if sys.argv[3] != "prepared":
        replace_with_retry(draft, path)
    os._exit(17)
"""
    child = subprocess.run(
        [sys.executable, "-c", script, str(state), str(target), phase], check=False
    )
    assert child.returncode == 17
    assert rows(state)[0][5:] == (None, "prepared", b"original")
    if phase == "later":
        target.write_bytes(b"later")
    if phase == "missing":
        target.unlink()
    if phase == "no scope":
        monkeypatch.setattr(ThreadFiles, "query_scope", lambda *_: None)
    read = file_history._hash

    def observe(path: Path) -> str | None:
        assert phase != "no scope"
        if phase == "unreadable":
            raise OSError("unavailable")
        return read(path)

    monkeypatch.setattr(file_history, "_hash", observe)
    before = target.read_bytes() if target.exists() else None
    expected = None if status == "uncertain" else hashlib.sha256(before or b"").hexdigest()
    with _client_lg(tmp_path, monkeypatch, model) as client:
        assert rows(state)[0][5:] == (expected, status, b"original")
        with sqlite3.connect(state / "file-history" / "file-history.sqlite") as db:
            assert db.execute("SELECT tool_outcome, active FROM saves").fetchone() == ("unknown", 0)
        assert client.delete("/api/threads/restart").status_code == 200
        assert not rows(state)
        assert (target.read_bytes() if target.exists() else None) == before


def test_restart_keeps_busy_publication_prepared(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coscribe import file_history
    from coscribe.tools import document_files

    from ..test_file_history import rows

    model = FakeToolCallingChatModel(responses=[AIMessage(content="ok")])
    with _client_lg(tmp_path, monkeypatch, model) as client:
        with client.websocket_connect("/ws/busy") as ws:
            _receive_until(ws, "history")
            ws.send_json({"type": "user_message", "text": "hello"})
            _receive_until(ws, "tasks_changed")
    state = tmp_path / "state"
    target = tmp_path / "workspace" / "note.txt"
    draft = target.with_suffix(".stage")
    target.write_bytes(b"old")
    draft.write_bytes(b"new")
    with document_files.reserve_files(target):
        file_history._prepare(
            file_history.FileRequest(
                state, "busy", "one", file_history.chat_cleanup.generation(state, "busy")
            ),
            target,
            draft,
        )
        # TestClient runs the lifespan in another thread while this reservation is held.
        with _client_lg(tmp_path, monkeypatch, model):
            assert rows(state)[0][5:] == (None, "prepared", b"old")
            assert file_history.deletion_blocker(state, "busy")
    with _client_lg(tmp_path, monkeypatch, model):
        assert rows(state)[0][6:] == ("not changed", b"old")
        assert file_history.deletion_blocker(state, "busy") is None
    assert target.read_bytes() == b"old"


def test_restart_protects_interrupted_save_of_persisted_waiting_turn(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coscribe import file_history
    from coscribe.conversation import ChatSessionLG

    from ..test_file_history import rows

    owners = []
    start = ChatSessionLG._run_model_turn

    def remember(*args, **kwargs):
        owners.append(file_history.current_request.get())
        return start(*args, **kwargs)

    monkeypatch.setattr(ChatSessionLG, "_run_model_turn", remember)
    model = FakeToolCallingChatModel(
        responses=[
            AIMessage(
                content="",
                tool_calls=[_tool_call("wait", "Write", {"path": "later.txt", "content": "hi"})],
            )
        ]
    )
    with _client_lg(tmp_path, monkeypatch, model) as client:
        with client.websocket_connect("/ws/waiting") as ws:
            _receive_until(ws, "history")
            ws.send_json({"type": "user_message", "text": "write hi"})
            _receive_until(ws, "approval_required")
    [owner] = owners
    assert owner is not None and owner.chat == "waiting"
    target = tmp_path / "workspace" / "earlier.txt"
    draft = target.with_suffix(".stage")
    target.write_bytes(b"old")
    draft.write_bytes(b"new")
    file_history._prepare(owner, target, draft)
    with _client_lg(tmp_path, monkeypatch, model) as client:
        assert rows(owner.state)[0][6:] == ("not changed", b"old")
        later = file_history.now() + file_history._LIFETIME + 1
        monkeypatch.setattr(file_history, "now", lambda: later)
        assert file_history.usage(owner.state) == 3
        with client.websocket_connect("/ws/waiting") as ws:
            _receive_until(ws, "approval_required")
    assert not (target.parent / "later.txt").exists()

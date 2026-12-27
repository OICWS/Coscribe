"""The selected file belongs to the submitted message, even after reconnect."""

import hashlib
import threading
from pathlib import Path

import pytest
from langchain_core.messages import AIMessage
from openpyxl import Workbook
from pptx import Presentation
from pypdf import PdfWriter

from coscribe.conversation import turn_text
from coscribe.runtime_lg.conversation_source import Transcript
from coscribe.tools import WorkspaceScope

from .helpers import FakeToolCallingChatModel, _client_lg, _receive_until, _unstamped

_OPEN = "/api/threads/bound/open-file"


def test_viewer_context_is_verified_per_message_and_survives_reload(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    model = FakeToolCallingChatModel(responses=[AIMessage(content="ok"), AIMessage(content="ok")])
    request = "只从 North.xls 读 B2，再把 North.xls 的 B2 值复制到 Rollup.xlsx 的 B2。"
    conflict = request.replace("把 North", "把 South")
    with _client_lg(tmp_path, monkeypatch, model) as client:
        book = tmp_path / "workspace" / "Rollup.xlsx"
        book.parent.mkdir(exist_ok=True)
        Workbook().save(book)
        opened = client.get(_OPEN, params={"path": book.name}).json()
        assert opened == {
            "path": str(book.resolve()),
            "type": "xlsx",
            "revision": hashlib.sha256(book.read_bytes()).hexdigest(),
        }
        with client.websocket_connect("/ws/bound") as ws:
            _receive_until(ws, "history")
            ws.send_json({"type": "user_message", "text": request, "open_file": opened})
            _receive_until(ws, "tasks_changed")
            ws.send_json({"type": "user_message", "text": conflict})
            _receive_until(ws, "tasks_changed")
        with client.websocket_connect("/ws/bound") as ws:
            entries = _unstamped(_receive_until(ws, "history")[-1]["entries"])
    first, second = model.received
    assert all(book.name not in str(m.content) for m in first if m.type == "system")
    assert first[-1].response_metadata["coscribe_open_file"] == opened
    assert opened["revision"] in first[-1].content and first[-1].content.endswith(request)
    assert "coscribe_open_file" not in second[-1].response_metadata
    assert opened["revision"] not in second[-1].content and second[-1].content.endswith(conflict)
    assert entries[0] == {"kind": "user", "text": request, "open_file": opened}
    assert entries[2] == {"kind": "user", "text": conflict}
    revoked = Transcript([first[-1]]).visible(WorkspaceScope(tmp_path / "other"))
    assert revoked.entries == [{"kind": "user", "text": "[Folder access changed]"}]


def test_stale_and_forged_viewer_context_never_reach_the_model(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, model) as client:
        file = tmp_path / "workspace" / "dock-checklist.pdf"
        file.parent.mkdir(exist_ok=True)
        pdf = PdfWriter()
        for _ in range(3):
            pdf.add_blank_page(612, 792)
        pdf.write(file)
        opened = client.get(_OPEN, params={"path": file.name}).json()
        assert opened["type"] == "pdf"
        with client.websocket_connect("/ws/bound") as ws:
            _receive_until(ws, "history")
            message = {
                "type": "user_message",
                "text": "Change only the printed footer on pages 2–3",
            }
            ws.send_json({**message, "open_file": {**opened, "type": "xlsx"}})
            assert "stale" in _receive_until(ws, "error")[-1]["message"]
            pdf.add_metadata({"/Title": "External change"})
            pdf.write(file)
            ws.send_json({**message, "open_file": opened})
            refusal = _receive_until(ws, "error")[-1]
            assert refusal["stale_open_file"] and "stale" in refusal["message"]
        assert not model.received


def test_viewer_rejects_out_of_scope_and_disguised_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        folder = tmp_path / "workspace"
        folder.mkdir(exist_ok=True)
        outside = tmp_path / "private.md"
        outside.write_text("private", encoding="utf-8")
        assert client.get(_OPEN, params={"path": str(outside)}).status_code == 404
        (folder / "real.md").write_text("# Dispatch", encoding="utf-8")
        assert client.get(_OPEN, params={"path": "real.md"}).json()["type"] == "markdown"
        Presentation().save(folder / "deck.pptx")
        assert client.get(_OPEN, params={"path": "deck.pptx"}).json()["type"] == "pptx"
        (folder / "deck.pptx").rename(folder / "deck.docx")
        assert client.get(_OPEN, params={"path": "deck.docx"}).status_code == 404
        for path in ("pretend.pdf", "pretend.docx", "pretend.pptx"):
            (folder / path).write_text("text", encoding="utf-8")
            assert client.get(_OPEN, params={"path": path}).status_code == 404


def test_stop_while_checking_the_file_never_submits_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    checking, release = threading.Event(), threading.Event()

    def blocked(*_args: object) -> bool:
        checking.set()
        release.wait(10)
        return True

    monkeypatch.setattr(turn_text, "still_open", blocked)
    model = FakeToolCallingChatModel(responses=[AIMessage(content="unexpected")])
    with _client_lg(tmp_path, monkeypatch, model) as client:
        with client.websocket_connect("/ws/bound") as ws:
            _receive_until(ws, "history")
            opened = {"path": "dock-checklist.pdf", "type": "pdf", "revision": "pending"}
            try:
                ws.send_json({"type": "user_message", "text": "Update it", "open_file": opened})
                assert checking.wait(10)
                ws.send_json({"type": "stop"})
                stopped = _receive_until(ws, "tasks_changed")[-2]
                assert stopped["text"] == "[stopped]" and stopped["unrecorded"]
            finally:
                release.set()
        assert not model.received


@pytest.mark.parametrize("stale", [False, True])
def test_edit_keeps_the_original_binding_or_refuses_before_truncating(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, stale: bool
) -> None:
    model = FakeToolCallingChatModel(responses=[AIMessage(content=t) for t in ("first", "edited")])
    with _client_lg(tmp_path, monkeypatch, model) as client:
        file = tmp_path / "workspace" / "North.md"
        file.parent.mkdir(exist_ok=True)
        file.write_text("first version", encoding="utf-8")
        opened = client.get(_OPEN, params={"path": file.name}).json()
        with client.websocket_connect("/ws/bound?identity=1") as ws:
            _receive_until(ws, "history")
            ws.send_json(
                {
                    "type": "user_message",
                    "text": "Read this",
                    "open_file": opened,
                    "request_id": "select",
                }
            )
            [saved] = [
                e for e in _receive_until(ws, "tasks_changed") if e["type"] == "message_saved"
            ]
            target = {"view_id": saved["view_id"], "message_id": saved["message_id"]}
            if stale:
                file.write_text("changed outside the viewer", encoding="utf-8")
            ws.send_json(
                {"type": "edit_message", **target, "request_id": "edit", "text": "Summarize this"}
            )
            if stale:
                assert ws.receive_json().get("stale_open_file") is True
                restored = ws.receive_json()
                assert restored["type"] == "history"
                assert restored["entries"][0]["text"] == "Read this"
                assert len(model.received) == 1
            else:
                _receive_until(ws, "tasks_changed")
                assert model.received[1][-1].response_metadata["coscribe_open_file"] == opened
                assert opened["revision"] in model.received[1][-1].content
        with client.websocket_connect("/ws/bound") as ws:
            entries = _unstamped(_receive_until(ws, "history")[-1]["entries"])
        assert entries[0] == {
            "kind": "user",
            "text": "Read this" if stale else "Summarize this",
            "open_file": opened,
        }
        assert entries[1]["text"] == ("first" if stale else "edited")


def test_previews_pin_the_package_that_was_shown(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from ..test_deck_arrange import _deck

    root = tmp_path / "workspace"
    root.mkdir()
    book = root / "Rollup.xlsx"
    Workbook().save(book)
    deck = _deck(root)
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        workbook = client.post("/api/attachment/xlsx", params={"path": book.name}).json()
        slides = client.get("/api/threads/bound/slides", params={"path": deck.name}).json()
        for path, preview in [(book, workbook), (deck, slides)]:
            shown = hashlib.sha256(path.read_bytes()).hexdigest()
            assert preview["fileRevision"] == shown
            # A replacement between the preview response and /open-file is a different source.
            if path == book:
                replacement = Workbook()
                replacement.active["A1"] = "new"
                replacement.save(book)
            else:
                Presentation().save(deck)
            current = client.get(_OPEN, params={"path": path.name}).json()
            assert current["revision"] != shown


def test_replacement_during_preview_cannot_label_old_cells_with_new_digest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coscribe.web import spreadsheet_preview

    def replace(path: Path, sheet: str | None) -> dict:
        path.write_bytes(b"different file")
        return {"sheets": ["old cells"]}

    monkeypatch.setattr(spreadsheet_preview, "read_spreadsheet", replace)
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        book = tmp_path / "workspace" / "Rollup.xlsx"
        book.parent.mkdir(exist_ok=True)
        Workbook().save(book)
        response = client.post("/api/attachment/xlsx", params={"path": book.name})
        assert response.status_code == 422
        assert "fileRevision" not in response.json()

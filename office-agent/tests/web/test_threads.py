# ruff: noqa: E402
"""Web tests: listing, grouping, renaming, deleting and naming threads."""

from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("langgraph", reason="needs the langgraph_spike extra installed")

from langchain_core.messages import (
    AIMessage,
    BaseMessage,
)
from langchain_core.outputs import ChatGeneration, ChatResult

from coscribe.conversation import ThreadMetaStore

from .helpers import (
    FakeToolCallingChatModel,
    _client_lg,
    _receive_until,
    _tool_call,
)


def test_closed_outputs_survive_restart_and_other_metadata_updates(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, model) as client:
        for closed in [{"deck.pptx": "v1"}, {"chart.png": "v2"}, {"deck.pptx": "v3"}]:
            response = client.post("/api/threads/outputs/meta", json={"closed_outputs": closed})
            assert response.status_code == 200
        client.post("/api/threads/outputs/meta", json={"archived": True})

    with _client_lg(tmp_path, monkeypatch, model) as client:
        activity = client.get("/api/threads/outputs/activity").json()
        assert activity["closed_outputs"] == {"deck.pptx": "v3", "chart.png": "v2"}
        assert client.get("/api/threads/other/activity").json()["closed_outputs"] == {}


def test_threads_can_be_grouped_archived_and_their_groups_renamed_and_deleted_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_model = FakeToolCallingChatModel(
        responses=[AIMessage(content="hi"), AIMessage(content="welcome back")]
    )
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        with client.websocket_connect("/ws/g1") as ws:
            ws.receive_json()
            ws.receive_json()
            ws.send_json({"type": "user_message", "text": "hello"})
            _receive_until(ws, "tasks_changed")

        moved = client.post("/api/threads/g1/meta", json={"group": " Reports "}).json()
        again = client.post("/api/threads/g1/meta", json={"group": "reports"}).json()
        archived = client.post("/api/threads/g1/meta", json={"archived": True}).json()
        with client.websocket_connect("/ws/g1") as ws:
            ws.receive_json()
            ws.receive_json()
            ws.send_json({"type": "user_message", "text": "again"})
            # Polling the file could hold it open while Windows replaces it.
            _receive_until(ws, "tasks_changed")
        revived = ThreadMetaStore(tmp_path / "state").get("g1")["archived"]
        client.post("/api/threads/g1/meta", json={"archived": True})
        listed = {t["thread_id"]: t for t in client.get("/api/threads").json()}
        renamed = client.post("/api/thread-groups/Reports/rename", json={"name": "Monthly"}).json()
        after_rename = client.get("/api/threads").json()[0]
        client.post("/api/threads/g1/meta", json={"group": "Other"})
        clash = client.post("/api/thread-groups/Other/rename", json={"name": "monthly"})
        blank = client.post("/api/threads/g1/meta", json={"group": "   "})
        client.post("/api/threads/g1/meta", json={"group": "Monthly"})
        deleted = client.delete("/api/thread-groups/Monthly").json()
        after_delete = client.get("/api/threads").json()[0]
        missing = client.delete("/api/thread-groups/Nope")
        client.delete("/api/threads/g1")
        leftover = (tmp_path / "state" / "g1.meta.json").exists()

    assert moved["group"] == "Reports" and moved["groups"] == ["Reports"]
    assert again["group"] == "Reports" and again["groups"] == ["Reports"]
    assert archived["archived"] is True
    assert revived is False
    assert listed["g1"]["group"] == "Reports" and listed["g1"]["archived"] is True
    assert renamed["groups"] == ["Monthly"] and after_rename["group"] == "Monthly"
    assert clash.status_code == 400
    assert blank.status_code == 200 and blank.json()["group"] is None
    assert deleted["groups"] == ["Other"] and after_delete["group"] is None
    assert missing.status_code == 404
    assert not leftover


def test_task_list_endpoint_reflects_task_create(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    call = _tool_call("call_1", "TaskCreate", {"content": "write the report"})
    fake_model = FakeToolCallingChatModel(
        responses=[
            AIMessage(content="", tool_calls=[call]),
            AIMessage(content="tracked it"),
            # The task is left open, so the plan check gives the model one more step.
            AIMessage(content=""),
        ]
    )
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        with client.websocket_connect("/ws/t5") as ws:
            ws.receive_json()  # state
            ws.receive_json()  # history
            ws.send_json({"type": "user_message", "text": "please plan this out"})
            _receive_until(ws, "tasks_changed")

        response = client.get("/api/threads/t5/tasks")

    assert response.status_code == 200
    tasks = response.json()
    assert len(tasks) == 1
    assert tasks[0]["content"] == "write the report"
    assert tasks[0]["status"] == "pending"


def test_every_builtin_tool_has_a_title_apart_from_its_id(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coscribe.tool_titles import TOOL_TITLES

    fake_model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        tools = client.get("/api/tools").json()["tools"]

    # The browser's tools are registered only when the desktop app's browser is reachable.
    from coscribe.tools import build_browser_tools

    names = [t["name"] for t in tools] + [f.__name__ for f in build_browser_tools("probe")]
    untitled = sorted(n for n in names if n not in TOOL_TITLES)
    assert untitled == [], f"add these tools to coscribe/tool_titles.py: {untitled}"
    titles = {t["name"]: t["title"] for t in tools}
    assert titles["Read"] == "Read"
    assert titles["Glob"] == "Glob"
    assert titles["Grep"] == "Grep"


def test_get_tools_lists_builtin_tools_with_metadata(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        response = client.get("/api/tools")

    assert response.status_code == 200
    tools = {tool["name"]: tool for tool in response.json()["tools"]}
    assert tools["WriteDocument"]["category"] == "documents"
    assert tools["WriteCells"]["requires_approval"] is True
    assert tools["TaskCreate"]["category"] == "tasks"
    assert tools["WebSearch"]["category"] == "web"
    assert tools["WebSearch"]["requires_approval"] is False
    assert tools["EditSpreadsheet"]["category"] == "documents"
    assert tools["EditSpreadsheet"]["requires_approval"] is True
    assert tools["RecalculateSpreadsheet"]["category"] == "documents"
    assert tools["RecalculateSpreadsheet"]["requires_approval"] is True
    assert tools["AddSlideChart"]["category"] == "documents"
    assert tools["AddSlideChart"]["requires_approval"] is True
    assert tools["AddSlideImage"]["category"] == "documents"
    assert tools["AddSlideImage"]["requires_approval"] is True
    assert tools["SetSpeakerNotes"]["category"] == "documents"
    assert tools["SetSpeakerNotes"]["requires_approval"] is True
    assert tools["SetTransition"]["category"] == "documents"
    assert tools["SetTransition"]["requires_approval"] is True
    assert tools["AddAnimation"]["category"] == "documents"
    assert tools["AddAnimation"]["requires_approval"] is True
    assert tools["AddLink"]["category"] == "documents"
    assert tools["AddLink"]["requires_approval"] is True
    assert tools["EditThemeColors"]["category"] == "documents"
    assert tools["EditThemeColors"]["requires_approval"] is True
    assert tools["RunPython"]["category"] == "scripts"
    assert tools["RunPython"]["risk_category"] == "EXEC"
    assert tools["RunPython"]["requires_approval"] is True
    assert tools["RunNode"]["category"] == "scripts"
    assert tools["RunNode"]["risk_category"] == "EXEC"
    assert tools["RunNode"]["requires_approval"] is True
    assert tools["SetSlideBackground"]["category"] == "documents"
    assert tools["SetSlideBackground"]["requires_approval"] is True
    assert tools["EditSlideText"]["category"] == "documents"
    assert tools["EditSlideText"]["requires_approval"] is True
    assert tools["DeleteSlide"]["category"] == "documents"
    assert tools["DeleteSlide"]["requires_approval"] is True
    assert tools["DuplicateSlide"]["category"] == "documents"
    assert tools["DuplicateSlide"]["requires_approval"] is True
    assert tools["MoveSlide"]["category"] == "documents"
    assert tools["MoveSlide"]["requires_approval"] is True
    assert tools["Edit"]["category"] == "filesystem"
    assert tools["Edit"]["requires_approval"] is True
    assert tools["MultiEdit"]["category"] == "filesystem"
    assert tools["MultiEdit"]["requires_approval"] is True
    assert tools["FileInfo"]["category"] == "filesystem"
    assert tools["FileInfo"]["requires_approval"] is False
    assert tools["DeleteFile"]["category"] == "filesystem"
    assert tools["DeleteFile"]["requires_approval"] is True
    assert tools["MoveFile"]["category"] == "filesystem"
    assert tools["MoveFile"]["requires_approval"] is True
    assert tools["CopyFile"]["category"] == "filesystem"
    assert tools["CopyFile"]["requires_approval"] is True
    assert tools["ListShapes"]["category"] == "documents"
    assert tools["ListShapes"]["requires_approval"] is False
    assert tools["EditShape"]["category"] == "documents"
    assert tools["EditShape"]["requires_approval"] is True
    assert tools["DeleteShape"]["category"] == "documents"
    assert tools["DeleteShape"]["requires_approval"] is True
    assert tools["ReplaceImage"]["category"] == "documents"
    assert tools["ReplaceImage"]["requires_approval"] is True
    assert tools["ListSlideOptions"]["category"] == "documents"
    assert tools["ListSlideOptions"]["requires_approval"] is False
    assert tools["AddIcon"]["category"] == "documents"
    assert tools["AddIcon"]["requires_approval"] is True
    assert tools["RecolorIcon"]["category"] == "documents"
    assert tools["RecolorIcon"]["requires_approval"] is True
    assert tools["EditTableCell"]["category"] == "documents"
    assert tools["EditTableCell"]["requires_approval"] is True
    assert tools["MergeTableCells"]["category"] == "documents"
    assert tools["MergeTableCells"]["requires_approval"] is True
    assert tools["SearchImages"]["category"] == "web"
    assert tools["SearchImages"]["requires_approval"] is False
    assert tools["DownloadImage"]["category"] == "web"
    assert tools["DownloadImage"]["requires_approval"] is True
    assert tools["AddTextBackdrop"]["category"] == "documents"
    assert tools["AddTextBackdrop"]["requires_approval"] is True
    assert tools["WaitUntil"]["category"] == "selfwake"
    assert tools["WaitUntil"]["requires_approval"] is True
    assert tools["ListWakeUps"]["category"] == "selfwake"
    assert tools["ListWakeUps"]["requires_approval"] is False


def test_get_commands_leaves_out_what_a_control_does(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        response = client.get("/api/commands")

    assert response.status_code == 200
    commands = response.json()
    names = {command["name"] for command in commands}
    own = {command["name"] for command in commands if command.get("source") == "app"}
    assert own == {"compact", "clear", "doctor", "fork", "init", "create-skill"}
    assert {"init", "compact", "clear", "fork", "create-skill"} <= names
    assert not {"plan", "accept-edits", "auto", "stop", "saveworkflow"} & names


def test_unknown_slash_command_is_still_rejected_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        with client.websocket_connect("/ws/t_slash_unknown") as ws:
            ws.receive_json()  # state
            ws.receive_json()  # history
            ws.send_json({"type": "user_message", "text": "/nope do something"})
            error = ws.receive_json()

    assert error["type"] == "error"
    assert "Unknown command: /nope" in error["message"]
    assert fake_model.i == 0


def test_get_threads_endpoint_includes_workspace_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    chosen = tmp_path / "project-e"
    fake_model = FakeToolCallingChatModel(
        responses=[AIMessage(content="hi"), AIMessage(content="hi again")]
    )
    chosen.mkdir()
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        env = client.post("/api/environments", json={"name": "E", "folders": [str(chosen)]})
        with client.websocket_connect("/ws/t_ws_list_a") as ws:
            ws.receive_json()  # state
            ws.receive_json()  # history
            ws.send_json({"type": "set_environment", "environment": env.json()["id"]})
            ws.receive_json()  # state
            ws.send_json({"type": "user_message", "text": "hello"})
            _receive_until(ws, "tasks_changed")

        with client.websocket_connect("/ws/t_ws_list_b") as ws:
            ws.receive_json()  # state
            ws.receive_json()  # history
            ws.send_json({"type": "user_message", "text": "hello again"})
            _receive_until(ws, "tasks_changed")

        threads = {t["thread_id"]: t for t in client.get("/api/threads").json()}

    assert threads["t_ws_list_a"]["workspace_root"] == str(chosen)
    assert threads["t_ws_list_b"]["workspace_root"] == str(tmp_path / "workspace")


def test_get_threads_endpoint_lists_saved_threads_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Regression test for a real, live-reported bug: list_threads used to
    glob settings.state_dir for *.json files -- the old runtime's storage
    shape, not this one's. runtime_lg persists conversation history in the
    shared AsyncSqliteSaver checkpointer, so that glob always came back
    empty and the session-switcher UI never showed any history, even
    though every thread's real state was sitting right there in the
    checkpoint database."""
    fake_model = FakeToolCallingChatModel(responses=[AIMessage(content="hi")])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        with client.websocket_connect("/ws/t_list1") as ws:
            ws.receive_json()  # state
            ws.receive_json()  # history
            ws.send_json({"type": "user_message", "text": "hello"})
            _receive_until(ws, "tasks_changed")

        response = client.get("/api/threads")

    assert response.status_code == 200
    threads = {t["thread_id"]: t for t in response.json()}
    assert "t_list1" in threads
    entry = threads["t_list1"]
    assert entry["preview"] == "hello"
    assert entry["message_count"] == 2  # the human "hello" + the AI's "hi" reply
    assert entry["updated_at"]  # a real ISO timestamp, not asserting the exact value


def test_get_threads_endpoint_strips_mode_note_and_sorts_by_recency_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Covers strip_mode_note (a live turn's mode-note prefix, e.g.
    "[normal mode: ...] ", shouldn't leak into the preview text a user
    never actually typed) and the most-recently-updated-first sort."""
    fake_model = FakeToolCallingChatModel(
        responses=[AIMessage(content="hi"), AIMessage(content="hi again")]
    )
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        with client.websocket_connect("/ws/t_older") as ws:
            ws.receive_json()  # state
            ws.receive_json()  # history
            ws.send_json({"type": "user_message", "text": "first thread"})
            _receive_until(ws, "tasks_changed")

        with client.websocket_connect("/ws/t_newer") as ws:
            ws.receive_json()  # state
            ws.receive_json()  # history
            ws.send_json({"type": "user_message", "text": "second thread"})
            _receive_until(ws, "tasks_changed")

        threads = client.get("/api/threads").json()

    assert [t["thread_id"] for t in threads] == ["t_newer", "t_older"]
    newer = threads[0]
    assert not newer["preview"].startswith("[")
    assert "second thread" in newer["preview"]


def test_delete_thread_endpoint_removes_checkpoints_and_tasks_sidecar_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coscribe.runtime import ToolMetadata
    from coscribe.tools import TaskToolkit, WakeRequest, WakeStore

    fake_model = FakeToolCallingChatModel(responses=[AIMessage(content="hi")])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        with client.websocket_connect("/ws/t_del1") as ws:
            ws.receive_json()  # state
            ws.receive_json()  # history
            ws.send_json({"type": "user_message", "text": "hello"})
            _receive_until(ws, "tasks_changed")

        TaskToolkit("t_del1", tmp_path / "state").create("write the report")
        assert (tmp_path / "state" / "t_del1.tasks.json").is_file()
        thread_ids = {t["thread_id"] for t in client.get("/api/threads").json()}
        assert "t_del1" in thread_ids

        wakes = WakeStore(tmp_path / "state")
        for thread_id in ["t_del1", "other"]:
            wakes.save(
                WakeRequest(
                    thread_id, thread_id, "event", "remind me", "2026-01-01", event_key="ready"
                )
            )
        writer = ToolMetadata(risk_category="WRITE_LOCAL")
        state = tmp_path / "state"
        for thread in ("t_del1", "other"):
            writer.claim_effect(state, thread, "call", "Write", {}).complete(thread)
        response = client.delete("/api/threads/t_del1")
        assert writer.claim_effect(state, "t_del1", "call", "Write", {}).acquired
        assert writer.claim_effect(state, "other", "call", "Write", {}).result == "other"
        assert [wake.thread_id for wake in wakes.list_pending()] == ["other"]

        assert response.status_code == 200
        assert response.json() == {"deleted": "t_del1", "trashed": []}
        assert not (tmp_path / "state" / "t_del1.tasks.json").exists()
        thread_ids = {t["thread_id"] for t in client.get("/api/threads").json()}
        assert "t_del1" not in thread_ids


def test_deleting_the_open_conversation_stops_its_turn_first(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A turn still waiting on an approval would write its checkpoint after the delete and bring
    the conversation back."""
    call = _tool_call("call_1", "Write", {"path": "note.txt", "content": "hi"})
    fake_model = FakeToolCallingChatModel(
        responses=[AIMessage(content="", tool_calls=[call]), AIMessage(content="stopped")]
    )
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        with client.websocket_connect("/ws/t_del_open") as ws:
            ws.receive_json()  # state
            ws.receive_json()  # history
            ws.send_json({"type": "user_message", "text": "write hi to note.txt"})
            approval = ws.receive_json()
            assert approval["type"] == "approval_required"

            response = client.delete("/api/threads/t_del_open")
            # Too late: the delete already ended the turn.
            ws.send_json({"type": "approval_response", "id": approval["id"], "approved": True})
            _receive_until(ws, "tasks_changed")

            assert response.status_code == 200
        thread_ids = {t["thread_id"] for t in client.get("/api/threads").json()}
        assert "t_del_open" not in thread_ids
    assert not (tmp_path / "workspace" / "note.txt").exists()


def test_delete_thread_endpoint_unknown_thread_404s_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        response = client.delete("/api/threads/nope")

    assert response.status_code == 404


def test_rename_thread_endpoint_overrides_preview_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_model = FakeToolCallingChatModel(responses=[AIMessage(content="hi")])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        with client.websocket_connect("/ws/t_rename1") as ws:
            ws.receive_json()  # state
            ws.receive_json()  # history
            ws.send_json({"type": "user_message", "text": "original first message"})
            _receive_until(ws, "tasks_changed")

        before = next(t for t in client.get("/api/threads").json() if t["thread_id"] == "t_rename1")
        assert "original first message" in before["preview"]

        response = client.post(
            "/api/threads/t_rename1/rename", json={"title": "Quarterly report draft"}
        )

        assert response.status_code == 200
        assert response.json() == {"thread_id": "t_rename1", "title": "Quarterly report draft"}
        after = next(t for t in client.get("/api/threads").json() if t["thread_id"] == "t_rename1")
        assert after["preview"] == "Quarterly report draft"


def test_rename_thread_endpoint_unknown_thread_404s_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        response = client.post("/api/threads/nope/rename", json={"title": "New title"})

    assert response.status_code == 404


def test_rename_thread_endpoint_rejects_blank_title_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_model = FakeToolCallingChatModel(responses=[AIMessage(content="hi")])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        with client.websocket_connect("/ws/t_rename2") as ws:
            ws.receive_json()  # state
            ws.receive_json()  # history
            ws.send_json({"type": "user_message", "text": "hello"})
            _receive_until(ws, "tasks_changed")

        response = client.post("/api/threads/t_rename2/rename", json={"title": "   "})

    assert response.status_code == 400


def test_delete_thread_endpoint_removes_title_sidecar_too(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_model = FakeToolCallingChatModel(responses=[AIMessage(content="hi")])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        with client.websocket_connect("/ws/t_del_title") as ws:
            ws.receive_json()  # state
            ws.receive_json()  # history
            ws.send_json({"type": "user_message", "text": "hello"})
            _receive_until(ws, "tasks_changed")

        client.post("/api/threads/t_del_title/rename", json={"title": "renamed"})
        assert (tmp_path / "state" / "t_del_title.title").is_file()

        response = client.delete("/api/threads/t_del_title")

        assert response.status_code == 200
        assert not (tmp_path / "state" / "t_del_title.title").exists()


def test_browse_dirs_lists_subdirectories_only_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Regression test for a real, live-reported bug: app.py never
    defined /api/browse-dirs at all (unlike web/app.py), even though the
    shared app.js frontend's Settings-panel folder picker calls it
    unconditionally -- clicking "select folder" 404'd and the picker
    modal opened with nothing in it, with no visible error."""
    (tmp_path / "Downloads").mkdir()
    (tmp_path / "Documents").mkdir()
    (tmp_path / "not_a_dir.txt").write_text("x", encoding="utf-8")
    fake_model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        response = client.get("/api/browse-dirs", params={"path": str(tmp_path)})

    assert response.status_code == 200
    body = response.json()
    resolved = tmp_path.resolve()
    assert body["path"] == str(resolved)
    # conftest points the app-data folder into tmp_path; whether a run writes it depends on
    # whether the working directory holds a `.env`, so it is left out.
    listed = [d for d in body["directories"] if d["name"] != "app-data"]
    assert listed == [
        {"name": "Documents", "path": str(resolved / "Documents")},
        {"name": "Downloads", "path": str(resolved / "Downloads")},
        # create_app_lg() auto-creates settings.skills_dir at startup --
        # the skills_by_name dict built for GET /api/skills/select_skills
        # validation calls load_skills(settings.skills_dir), which
        # creates it if missing.
        {"name": "skills", "path": str(resolved / "skills")},
        # The lifespan also opens the AsyncSqliteSaver checkpointer under
        # settings.state_dir (tmp_path/state), creating that directory too
        # -- app.py's equivalent test has no state_dir-creating lifespan
        # step, so this entry is specific to runtime_lg.
        {"name": "state", "path": str(resolved / "state")},
    ]
    assert body["parent"] == str(resolved.parent)


def test_browse_dirs_defaults_to_home_when_no_path_given_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        response = client.get("/api/browse-dirs")

    assert response.status_code == 200
    assert response.json()["path"] == str(Path.home().resolve())


def test_browse_dirs_nonexistent_path_returns_error_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        response = client.get("/api/browse-dirs", params={"path": str(tmp_path / "does-not-exist")})

    assert response.status_code == 200
    assert "error" in response.json()


def test_browse_dirs_file_path_returns_error_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    file_path = tmp_path / "a.txt"
    file_path.write_text("x", encoding="utf-8")
    fake_model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        response = client.get("/api/browse-dirs", params={"path": str(file_path)})

    assert response.status_code == 200
    assert "error" in response.json()


class _TitlingModel(FakeToolCallingChatModel):
    """Answers the naming request on its own, so that it neither takes a
    scripted reply nor depends on whether it comes before or after the
    turn's own call."""

    title_reply: str = '"Q3 销售汇总"'

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        if "Name this conversation" in str(messages[0].content):
            self.received.append(list(messages))
            return ChatResult(
                generations=[ChatGeneration(message=AIMessage(content=self.title_reply))]
            )
        return super()._generate(messages, stop, run_manager, **kwargs)


def test_a_conversation_is_named_from_its_first_message_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_model = _TitlingModel(responses=[AIMessage(content="Here's the summary.")])
    with _client_lg(tmp_path, monkeypatch, fake_model, auto_title_threads=True) as client:
        with client.websocket_connect("/ws/t_named") as ws:
            ws.receive_json()  # state
            ws.receive_json()  # history
            ws.send_json({"type": "user_message", "text": "帮我汇总一下第三季度的销售数据"})
            titled = _receive_until(ws, "thread_titled")[-1]
            _receive_until(ws, "tasks_changed")
        threads = client.get("/api/threads").json()

    assert titled == {"type": "thread_titled", "title": "Q3 销售汇总"}
    [thread] = [t for t in threads if t["thread_id"] == "t_named"]
    assert thread["preview"] == "Q3 销售汇总"
    [title_request] = [
        str(m[-1].content) for m in fake_model.received if "Name this" in str(m[0].content)
    ]
    # Asked for before there is a reply, so a long first turn is not unnamed.
    assert title_request == "User: 帮我汇总一下第三季度的销售数据"


@pytest.mark.parametrize(
    ("goal", "narration"),
    [
        ("Prepare the monthly report", "I’ll list the working directory …"),
        ("Answer questions about the PDF", "I can’t determine those answers because…"),
    ],
)
def test_a_narrated_title_falls_back_to_the_users_goal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, goal: str, narration: str
) -> None:
    model = _TitlingModel(responses=[AIMessage(content="Done.")], title_reply=narration)
    with _client_lg(tmp_path, monkeypatch, model, auto_title_threads=True) as client:
        with client.websocket_connect("/ws/t_goal") as ws:
            ws.receive_json()  # state
            ws.receive_json()  # history
            ws.send_json({"type": "user_message", "text": goal})
            titled = _receive_until(ws, "thread_titled")[-1]
            _receive_until(ws, "tasks_changed")
        threads = client.get("/api/threads").json()

    assert titled["title"] == goal
    [thread] = [t for t in threads if t["thread_id"] == "t_goal"]
    assert thread["preview"] == goal


def test_deleting_a_conversation_lets_go_of_its_environment_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("", encoding="utf-8")
    fake_model = FakeToolCallingChatModel(responses=[AIMessage(content="hi")])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        env = client.post("/api/environments", json={"name": "Reports"}).json()
        with client.websocket_connect("/ws/envthread") as ws:
            _receive_until(ws, "history")
            ws.send_json({"type": "set_environment", "environment": env["id"]})
            assert _receive_until(ws, "state")[-1]["environment"] == env["id"]
            ws.send_json({"type": "user_message", "text": "hello"})
            _receive_until(ws, "agent_message")
        used = client.get("/api/environments").json()["environments"]
        client.delete("/api/threads/envthread")
        after = client.get("/api/environments").json()["environments"]

    assert [e["used_by"] for e in used if e["id"] == env["id"]] == [1]
    assert [e["used_by"] for e in after if e["id"] == env["id"]] == [0]


def test_deleting_a_conversation_forgets_its_waiting_messages(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_model = FakeToolCallingChatModel(responses=[AIMessage(content="hi")])
    with _client_lg(tmp_path, monkeypatch, fake_model) as client:
        with client.websocket_connect("/ws/b") as ws:
            ws.receive_json()
            ws.receive_json()
            ws.send_json({"type": "user_message", "text": "hello"})
            _receive_until(ws, "tasks_changed")
        inbox = tmp_path / "state" / "b.inbox.json"
        inbox.write_text("[]", encoding="utf-8")

        client.delete("/api/threads/b")

        assert not inbox.exists()


class _SuggestingModel(FakeToolCallingChatModel):
    """Answers the prediction request on its own, like _TitlingModel does for naming."""

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        if "predict what the user will type next" in str(messages[0].content):
            self.received.append(list(messages))
            return ChatResult(
                generations=[ChatGeneration(message=AIMessage(content="“把第二张也补回来”"))]
            )
        return super()._generate(messages, stop, run_manager, **kwargs)


def test_a_finished_turn_offers_the_next_message_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_model = _SuggestingModel(responses=[AIMessage(content="第一张已经补回来了。")])
    with _client_lg(tmp_path, monkeypatch, fake_model, prompt_suggestions=True) as client:
        with client.websocket_connect("/ws/t_suggest") as ws:
            ws.receive_json()  # state
            ws.receive_json()  # history
            ws.send_json({"type": "user_message", "text": "把第一张补回来"})
            suggestion = _receive_until(ws, "prompt_suggestion")[-1]

    assert suggestion == {"type": "prompt_suggestion", "text": "把第二张也补回来"}
    [request] = [m for m in fake_model.received if "predict what" in str(m[0].content)]
    assert "把第一张补回来" in str(request[-1].content)
    assert "第一张已经补回来了" in str(request[-1].content)


def test_no_suggestion_is_made_when_the_setting_is_off_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_model = _SuggestingModel(responses=[AIMessage(content="Done.")])
    with _client_lg(tmp_path, monkeypatch, fake_model, prompt_suggestions=False) as client:
        with client.websocket_connect("/ws/t_nosuggest") as ws:
            ws.receive_json()
            ws.receive_json()
            ws.send_json({"type": "user_message", "text": "hi"})
            _receive_until(ws, "tasks_changed")

    assert not [m for m in fake_model.received if "predict what" in str(m[0].content)]


class _FailingModel(_TitlingModel):
    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        raise RuntimeError("this key has no access to the small model")


@pytest.mark.parametrize("small_works", [True, False])
def test_the_title_comes_from_the_side_job_model_and_from_the_main_one_when_it_fails_lg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, small_works: bool
) -> None:
    from coscribe.conversation import agent_assembly

    small = _TitlingModel(responses=[]) if small_works else _FailingModel(responses=[])
    built: list[str] = []

    def resolve(model: str, custom_providers: Any = None) -> Any:
        built.append(model)
        return small

    monkeypatch.setattr(agent_assembly, "resolve_chat_model", resolve)
    main = _TitlingModel(responses=[AIMessage(content="Here's the summary.")])
    overrides = {"auto_title_threads": True, "side_model": "fake:small"}
    with _client_lg(tmp_path, monkeypatch, main, **overrides) as client:
        with client.websocket_connect("/ws/t_small") as ws:
            ws.receive_json()  # state
            ws.receive_json()  # history
            ws.send_json({"type": "user_message", "text": "summarize Q3 sales"})
            titled = _receive_until(ws, "thread_titled")[-1]
            _receive_until(ws, "tasks_changed")

    assert titled["title"] == "Q3 销售汇总"
    assert built == ["fake:small"]

    def asked_for_a_title(model: _TitlingModel) -> bool:
        return any("Name this" in str(m[0].content) for m in model.received)

    assert asked_for_a_title(small) is small_works
    assert asked_for_a_title(main) is not small_works


def test_invalid_thread_ids_are_refused_before_opening_state_files(tmp_path, monkeypatch):
    from starlette.websockets import WebSocketDisconnect

    model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, model) as client:
        for name in ("bad%5Cname", "C%3Aname", "CON", "bad%2Aname"):
            assert client.get(f"/api/threads/{name}/tasks").status_code == 400
        with pytest.raises(WebSocketDisconnect) as error, client.websocket_connect("/ws/NUL"):
            pytest.fail("Invalid conversation accepted")
        assert error.value.code == 1008

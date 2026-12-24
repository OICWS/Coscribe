# ruff: noqa: E402
"""Web tests: the running app removes unused previews and keeps those of its chats."""

import os
import time
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest

pytest.importorskip("langgraph", reason="needs the langgraph_spike extra installed")

from langchain_core.messages import AIMessage

from coscribe.conversation import preview_cleanup
from coscribe.conversation import session as conversation_session

from .helpers import (
    FakeToolCallingChatModel,
    _client_lg,
    _receive_until,
    _run_turn,
    _tool_call,
    _wait_until,
)


def _picture(tmp_path: Path) -> Path:
    path = tmp_path / "state" / "previews" / f"{uuid4().hex}.png"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"pixels")
    then = time.time() - 2 * preview_cleanup.YOUNG
    os.utime(path, (then, then))
    return path


@pytest.fixture
def clean_all_the_time(monkeypatch: pytest.MonkeyPatch) -> None:
    for name, seconds in {
        "START_DELAY": 0,
        "HOUR": 0.05,
        "RUN_EVERY": 0,
        "_PAUSE": 0,
        "_SETTLE": 0,
    }.items():
        monkeypatch.setattr(preview_cleanup, name, seconds)


def _cleaned(tmp_path: Path) -> None:
    unused = _picture(tmp_path)
    _wait_until(lambda: not unused.exists())


@pytest.mark.usefixtures("clean_all_the_time")
def test_a_fork_keeps_the_pictures_of_the_chat_it_came_from(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    shown = _picture(tmp_path)
    # Young until the chat that names it exists: the app cleans from its start.
    os.utime(shown)
    model = FakeToolCallingChatModel(responses=[AIMessage(content=f"Drawn: {shown.name}")])
    with _client_lg(tmp_path, monkeypatch, model) as client:
        _run_turn(client, "parent", "write it", accept_edits=False)
        os.utime(shown, (0, 0))
        fork = client.post("/api/threads/parent/fork", json={"title": "Plan B"}).json()
        assert client.delete("/api/threads/parent").status_code == 200
        _cleaned(tmp_path)
        assert client.get(f"/api/previews/{shown.name}").status_code == 200

        assert client.delete(f"/api/threads/{fork['thread_id']}").status_code == 200
        _wait_until(lambda: not shown.exists())


@pytest.mark.usefixtures("clean_all_the_time")
def test_an_open_approval_keeps_the_pictures_on_its_card(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    drawn: list[Path] = []

    async def draw(*_args: Any, **_kwargs: Any) -> tuple[str, str]:
        drawn.extend([_picture(tmp_path), _picture(tmp_path)])
        for path in drawn:
            os.utime(path)
        return drawn[0].name, drawn[1].name

    monkeypatch.setattr(conversation_session, "build_document_edit_preview", draw)
    call = _tool_call("c1", "Write", {"path": "a.txt", "content": "hi"})
    model = FakeToolCallingChatModel(
        responses=[AIMessage(content="", tool_calls=[call]), AIMessage(content="done")]
    )
    with (
        _client_lg(tmp_path, monkeypatch, model) as client,
        client.websocket_connect("/ws/asks") as ws,
    ):
        ws.receive_json()  # state
        ws.receive_json()  # history
        ws.send_json({"type": "user_message", "text": "write hi"})
        card = _receive_until(ws, "approval_required")[-1]
        assert card["before_preview"] == drawn[0].name
        for path in drawn:
            os.utime(path, (0, 0))
        _cleaned(tmp_path)
        assert all(path.exists() for path in drawn)

        ws.send_json({"type": "approval_response", "id": card["id"], "approved": False})
        _receive_until(ws, "tasks_changed")
        _wait_until(lambda: not any(path.exists() for path in drawn))

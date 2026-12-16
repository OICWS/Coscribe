"""A panel edit to an artboard and its undo step survive a stop between them (#1381).

The step is written as pending before the edit; on reopen it counts only if the page holds exactly
what the edit wrote, so there is never an edit without its undo, and neither an edit that never
landed nor a later change by anything else is taken back by it.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest
from langchain_core.messages import AIMessage

from coscribe import tools
from coscribe.web.routes import design as design_routes

from .helpers import FakeToolCallingChatModel, _client_lg

ELEMENT = "/api/threads/t_board/canvas/element"
PAGE = {"page": "ui.design/home.html"}


class Stopped(Exception):
    """Stands for the app stopping at that point."""


def _canvas(workspace: Path) -> Path:
    (workspace / "ui.design").mkdir(parents=True)
    (workspace / "ui.design.json").write_text(
        json.dumps({"boards": [{"id": "home", "file": "home.html"}]}), encoding="utf-8"
    )
    page = workspace / "ui.design" / "home.html"
    page.write_text("<p>home</p>", encoding="utf-8")
    return page


def _edit(page: Path, color: str) -> dict[str, Any]:
    return {
        **PAGE,
        "revision": hashlib.sha256(page.read_bytes()).hexdigest(),
        "element": "0",
        "tag": "p",
        "style": {"color": color},
    }


def _steps(client: Any) -> dict[str, Any]:
    return client.get(f"{ELEMENT}/steps", params=PAGE).json()


def _undo(client: Any) -> Any:
    return client.post(f"{ELEMENT}/undo", json={**PAGE, "revision": _steps(client)["revision"]})


@pytest.mark.parametrize("stop", ["before the edit", "after the edit"])
def test_a_stop_between_the_edit_and_its_undo_leaves_neither_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, stop: str
) -> None:
    page = _canvas(tmp_path / "workspace")
    model = FakeToolCallingChatModel(responses=[AIMessage(content="done")])
    with _client_lg(tmp_path, monkeypatch, model) as client:
        assert client.put(ELEMENT, json=_edit(page, "red")).json() == {"ok": True}
        red = page.read_text(encoding="utf-8")

        def stopped(*_args: Any, **_kwargs: Any) -> None:
            raise Stopped(stop)

        with monkeypatch.context() as patch, pytest.raises(Stopped):
            if stop == "before the edit":
                patch.setattr(tools.document_files, "publish_text", stopped)
            else:
                patch.setattr(design_routes, "remember_board_edit", stopped)
            client.put(ELEMENT, json=_edit(page, "blue"))

        if stop == "before the edit":
            # The old pair: the page and the one step there were.
            assert page.read_text(encoding="utf-8") == red
            assert _steps(client)["undo"] == 1
        else:
            # The new page, and its undo.
            assert "color: blue" in page.read_text(encoding="utf-8")
            assert _steps(client)["undo"] == 2
            assert _undo(client).json() == {"ok": True, "undo": 1, "redo": 1}
            assert page.read_text(encoding="utf-8") == red
        assert _undo(client).json()["ok"] is True
        assert page.read_text(encoding="utf-8") == "<p>home</p>"


def test_a_change_after_the_stopped_edit_is_not_taken_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    page = _canvas(tmp_path / "workspace")
    model = FakeToolCallingChatModel(responses=[AIMessage(content="done")])
    with _client_lg(tmp_path, monkeypatch, model) as client:

        def stopped(*_args: Any, **_kwargs: Any) -> None:
            raise Stopped("after the edit")

        with monkeypatch.context() as patch, pytest.raises(Stopped):
            patch.setattr(design_routes, "remember_board_edit", stopped)
            client.put(ELEMENT, json=_edit(page, "red"))
        page.write_text("<p>written by someone else</p>", encoding="utf-8")

        assert _steps(client)["undo"] == 0
        assert _undo(client).status_code == 409
        assert page.read_text(encoding="utf-8") == "<p>written by someone else</p>"

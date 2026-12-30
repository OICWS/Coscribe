"""A picture attached to a message, or to a note added while a reply is being worked on, meets the
workspace's rules on reading before the model gets it (decision 0106)."""

from __future__ import annotations

import base64
from io import BytesIO
from pathlib import Path
from typing import Any

import pytest
from langchain_core.messages import AIMessage
from PIL import Image

from .helpers import _receive_until, _tool_call
from .test_workflow_rules import Place

RULE = "Read(**/plan*.png)"


@pytest.fixture
def place(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Place:
    place = Place(tmp_path, monkeypatch)
    place.model.profile = {"image_inputs": True}
    return place


def _attached(client: Any, name: str, colour: str) -> tuple[str, str]:
    """A picture as the message box attaches it: what goes with the message, and its saved path."""
    drawn = BytesIO()
    Image.new("RGB", (30, 20), colour).save(drawn, format="PNG")
    upload = {"file": (name, drawn.getvalue(), "image/png")}
    saved = client.post("/api/upload", data={"thread_id": "t1"}, files=upload).json()["path"]
    return "data:image/png;base64," + base64.b64encode(drawn.getvalue()).decode(), saved


def _note(*paths: str) -> str:
    return f"look\n\n(Attached files, now in the workspace: {', '.join(paths)})"


def _until_done(ws: Any, answer: bool) -> list[dict[str, Any]]:
    """The turn's events, each card for a picture answered with `answer`."""
    events = [ws.receive_json()]
    while events[-1]["type"] != "tasks_changed":
        if events[-1]["type"] == "approval_required":
            assert events[-1]["asked_because"] == "workspace_rule"
            ws.send_json({"type": "approval_response", "id": events[-1]["id"], "approved": answer})
        events.append(ws.receive_json())
    return events


def _given(place: Place) -> str:
    return str([message.content for message in place.model.received[-1]])


@pytest.mark.parametrize("during_a_reply", [False, True], ids=["message", "note"])
@pytest.mark.parametrize(
    ("verdict", "answer", "sent"),
    [("deny", True, False), ("ask", False, False), ("ask", True, True)],
)
def test_a_picture_a_rule_names_waits_for_the_rule(
    place: Place, during_a_reply: bool, verdict: str, answer: bool, sent: bool
) -> None:
    place.rules(**{verdict: [RULE]})
    write = _tool_call("w", "Write", {"path": "a.txt", "content": "x"})
    first = [AIMessage(content="", tool_calls=[write])] if during_a_reply else []
    place.model.responses = [*first, AIMessage(content="ok")]
    with place.open() as client:
        plan, path = _attached(client, "plan.png", "red")
        other, open_path = _attached(client, "open.png", "blue")
        message = {"text": _note(path, open_path), "images": [plan, other]}
        with client.websocket_connect("/ws/t1") as ws:
            _receive_until(ws, "history")
            if during_a_reply:
                ws.send_json({"type": "user_message", "text": "write it"})
                card = _receive_until(ws, "approval_required")[-1]
                ws.send_json({"type": "steer", "id": "s1", **message})
                ws.send_json({"type": "approval_response", "id": card["id"], "approved": True})
            else:
                ws.send_json({"type": "user_message", **message})
            events = _until_done(ws, answer)
        with client.websocket_connect("/ws/t1") as ws:
            history = _receive_until(ws, "history")[-1]

    given = _given(place)
    assert other in given and (plan in given) == sent
    assert (RULE in given) == (verdict == "deny") and ("not shown" in given) == (not sent)
    kept = [event for event in events if event["type"] == "picture_held"]
    held = {"type": "picture_held", "path": path, "rule": RULE}
    assert kept == ([held] if verdict == "deny" else [])
    cards = [event["arguments"] for event in events if event["type"] == "approval_required"]
    assert cards == ([{"path": path}] if verdict == "ask" else [])
    entry = next(e for e in reversed(history["entries"]) if e["kind"] in ("user", "steer"))
    assert entry["text"] == "look" and entry["files"] == [path, open_path]
    assert entry["images"] == ([plan, other] if sent else [other])


def test_a_picture_that_was_not_saved_goes_by_its_kind(place: Place) -> None:
    place.rules(deny=["Read(**/*.png)"])
    place.model.responses = [AIMessage(content="ok")]
    with place.open() as client, client.websocket_connect("/ws/t1") as ws:
        _receive_until(ws, "history")
        shot = "data:image/{};base64," + base64.b64encode(b"taken in the app").decode()
        images = [shot.format("png"), shot.format("jpeg")]
        ws.send_json({"type": "user_message", "text": "look", "images": images})
        events = _until_done(ws, True)
    given = _given(place)
    assert images[0] not in given and images[1] in given
    assert [e["path"] for e in events if e["type"] == "picture_held"] == ["picture.png"]


def test_a_yes_to_a_picture_counts_for_its_file_in_that_turn(place: Place) -> None:
    place.rules(ask=[RULE])
    with place.open() as client, client.websocket_connect("/ws/t1") as ws:
        _receive_until(ws, "history")
        plan, path = _attached(client, "plan.png", "red")
        look = _tool_call("v", "ViewImage", {"path": path})
        place.model.responses = [AIMessage(content="", tool_calls=[look]), AIMessage(content="ok")]
        ws.send_json({"type": "user_message", "text": _note(path), "images": [plan]})
        events = _until_done(ws, True)
    assert [e["type"] for e in events].count("approval_required") == 1


@pytest.mark.parametrize("end", ["stop", "leave"])
def test_a_turn_that_ends_while_the_person_is_asked_sends_nothing(place: Place, end: str) -> None:
    place.rules(ask=[RULE])
    place.model.responses = [AIMessage(content="ok")]
    with place.open() as client:
        plan, path = _attached(client, "plan.png", "red")
        with client.websocket_connect("/ws/t1") as ws:
            _receive_until(ws, "history")
            ws.send_json({"type": "user_message", "text": _note(path), "images": [plan]})
            _receive_until(ws, "approval_required")
            if end == "stop":
                ws.send_json({"type": "stop"})
                _receive_until(ws, "tasks_changed")
        with client.websocket_connect("/ws/t1") as ws:
            _receive_until(ws, "history")
            assert not place.model.received
            ws.send_json({"type": "user_message", "text": "hello"})
            _receive_until(ws, "tasks_changed")
    assert plan not in str(place.model.received)

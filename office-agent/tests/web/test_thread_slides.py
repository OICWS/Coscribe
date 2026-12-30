"""The index in a Slides request belongs to the revision the person saw."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from coscribe.tools.office.pptx import add_comment, read_comments

from ..test_deck_arrange import NEW, _deck, _names
from ..test_deck_edit_safety import _snapshot
from .helpers import FakeToolCallingChatModel, TokenClient, _client_lg

_URL = "/api/threads/t_review/slides"
_PATH = {"path": "deck.pptx"}


def _read(client: TokenClient) -> dict[str, Any]:
    response = client.get(_URL, params=_PATH)
    assert response.status_code == 200
    return response.json()


def _apply(client: TokenClient, route: str, action: str, **fields: Any) -> None:
    body = {**_PATH, "version": _read(client)["version"], "action": action, **fields}
    assert client.post(f"{_URL}/{route}", json=body).status_code == 200


def _comment(deck: Path) -> None:
    add_comment(
        deck, slide="02-cards", text="Keep", author="A", x=0.4, y=0.5, element="", sent=False
    )


@pytest.mark.parametrize("action", ["move", "duplicate", "delete", "insert"])
def test_arrange_requires_the_order_on_screen(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, action: str
) -> None:
    root = tmp_path / "workspace"
    root.mkdir()
    deck = _deck(root)
    _comment(deck)
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        before = _snapshot(root)
        shown = _read(client)
        assert _snapshot(root) == before
        request = {**_PATH, "action": action, "index": 0, "source": NEW, "to": 1}
        url = f"{_URL}/arrange"
        assert client.post(url, json=request).status_code == 409
        assert _snapshot(root) == before
        _apply(client, "arrange", "move", index=1, to=0)
        moved = _snapshot(root)
        stale = client.post(url, json={**request, "version": shown["version"]})
        assert stale.status_code == 409 and stale.json()["changed"] == "deck"
        assert _snapshot(root) == moved
        assert _names(deck) == ["01-cards.svg", "02-cover.svg"]
        assert read_comments(deck)[0]["slide"] == "01-cards"
        _apply(client, "arrange", "delete", index=1)
        assert _names(deck) == ["01-cards.svg"] and read_comments(deck)[0]["text"] == "Keep"


@pytest.mark.parametrize("action", ["undo", "redo", "discard"])
def test_history_requires_the_same_branch_and_position(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, action: str
) -> None:
    root = tmp_path / "workspace"
    root.mkdir()
    deck = _deck(root)
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        _apply(client, "arrange", "duplicate", index=0)
        if action == "redo":
            _apply(client, "history", "undo")
        shown = _read(client)
        if action == "redo":
            # The same two pages are on screen, but the next redo would insert a new slide.
            _apply(client, "arrange", "insert", index=0, source=NEW)
            _apply(client, "history", "undo")
            assert _names(deck) == [s["name"] for s in shown["slides"]]
        else:
            _apply(client, "arrange", "move", index=1, to=0)
        now = _snapshot(root)
        for guard in ({}, {"version": shown["version"]}):
            body = {**_PATH, "action": action, **guard}
            assert client.post(f"{_URL}/history", json=body).status_code == 409
            assert _snapshot(root) == now
        _apply(client, "history", action)
        assert _snapshot(root) != now


@pytest.mark.parametrize("change", ["comment", "source"])
def test_delete_cannot_remove_a_later_comment_or_unbuilt_source(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, change: str
) -> None:
    root = tmp_path / "workspace"
    root.mkdir()
    deck = _deck(root)
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        shown = _read(client)
        if change == "comment":
            _comment(deck)
        else:
            page = root / "pages" / "02-cards.svg"
            page.write_bytes(page.read_bytes() + b"\n<!-- new work -->")
        now = _snapshot(root)
        body = {**_PATH, "action": "delete", "index": 1, "version": shown["version"]}
        assert client.post(f"{_URL}/arrange", json=body).status_code == 409
        assert _snapshot(root) == now


@pytest.mark.parametrize("index", [0, 1])
def test_identical_source_does_not_make_two_covers_interchangeable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, index: int
) -> None:
    root = tmp_path / "workspace"
    root.mkdir()
    deck = _deck(root)
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        _apply(client, "arrange", "duplicate", index=0)
        read = client.get(f"{_URL}/{index}/parts", params=_PATH).json()
        assert _read(client)["slides"][index]["version"] == read["version"]
        if index == 0:
            _apply(client, "arrange", "move", index=1, to=0)
        else:
            # The next copy takes both the file name and the contents of the first copy.
            _apply(client, "arrange", "duplicate", index=0)
            assert _names(deck)[1:3] == ["02-cover-copy.svg", "03-cover-copy.svg"]
        now = _snapshot(root)
        old = {**_PATH, "version": read["version"], "source": read["source"]}
        assert client.put(f"{_URL}/{index}/source", json=old).status_code == 409
        assert _snapshot(root) == now


def _disk(root: Path) -> dict[Path, tuple[bytes, int]]:
    return {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in root.rglob("*") if p.is_file()}


def test_open_preview_and_switch_leave_a_renamed_deck_untouched(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "workspace"
    root.mkdir()
    deck = _deck(root).rename(root / "renamed.pptx")
    params = {"path": deck.name}
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        before = _disk(root)
        shown = client.get(_URL, params=params).json()
        assert not shown["changed"]
        for index in (0, 1, 0):
            assert client.get(f"{_URL}/{index}/svg", params=params).status_code == 200
            parts = client.get(f"{_URL}/{index}/parts", params=params).json()
            assert parts["version"] == shown["slides"][index]["version"]
        assert _disk(root) == before


@pytest.mark.parametrize("action", ["move", "delete"])
def test_old_slide_save_conflicts_after_arrangement_without_touching_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, action: str
) -> None:
    root = tmp_path / "workspace"
    root.mkdir()
    _deck(root)
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        index = 1
        parts = client.get(f"{_URL}/{index}/parts", params=_PATH).json()
        _apply(client, "arrange", action, index=index, to=0)
        before = _disk(root)
        body = {**_PATH, "version": parts["version"], "source": NEW}
        assert client.put(f"{_URL}/{index}/source", json=body).status_code == 409
        assert _disk(root) == before
        if action == "move":
            moved = _read(client)["slides"][0]
            assert moved["slide_id"] == parts["slide_id"]
            assert moved["version"] != parts["version"]
        _apply(client, "history", "undo")
        assert _read(client)["slides"][index]["slide_id"] == parts["slide_id"]


@pytest.mark.parametrize("change", ["move", "delete", "restyle"])
def test_card_object_edit_conflicts_without_touching_any_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, change: str
) -> None:
    from xml.etree import ElementTree as ET

    from ..test_deck_edit import _deck as build_sections

    root = tmp_path / "workspace"
    source = (
        '<section><p style="left:50px;top:30px;width:500px;height:90px">Original</p>'
        '<x-shape id="band" data-shape="rect" '
        'style="left:50px;top:180px;width:500px;height:40px;background:#335577"/></section>'
    )
    build_sections(root, ("01.html", source))
    url = f"{_URL}/0"
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:

        def read():
            return client.get(f"{url}/parts", params=_PATH).json()

        before = _disk(root)
        first = read()
        target, band = [item["object_id"] for item in first["parts"]]
        assert target and band == "band" and target != band
        assert read()["source"] == first["source"]
        assert _disk(root) == before
        page = ET.fromstring(first["source"])
        assert page[0].get("id") == target
        page[0].text = "Pending"
        stale = {
            **_PATH,
            "source": ET.tostring(page, encoding="unicode"),
            "version": first["version"],
        }

        other = ET.fromstring(first["source"])
        removed = []
        if change == "move":
            other[0].set("style", other[0].attrib["style"].replace("50px", "80px"))
            other.insert(0, other[-1])
            del other[-1]
        elif change == "delete":
            del other[0]
            removed.append(target)
        else:
            other[0].set("style", other[0].attrib["style"] + ";color:#884422")
        update = {
            **_PATH,
            "version": first["version"],
            "removed_ids": removed,
            "source": ET.tostring(other, encoding="unicode"),
        }
        assert client.put(f"{url}/source", json=update).status_code == 200
        current = read()
        assert [item["object_id"] for item in current["parts"]] == [e.get("id") for e in other]
        after = _disk(root)
        assert client.put(f"{url}/source", json=stale).status_code == 409
        assert _disk(root) == after
        _apply(client, "history", "undo")
        assert read()["source"] == first["source"]


def test_a_fresh_revision_cannot_substitute_a_different_object_id(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "workspace"
    root.mkdir()
    _deck(root)
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        read = client.get(f"{_URL}/0/parts", params=_PATH).json()
        before = _disk(root)
        target = read["parts"][0]["object_id"]
        wrong = read["source"].replace(f'id="{target}"', 'id="unknown"', 1)
        body = {**_PATH, "version": read["version"], "source": wrong}
        assert client.put(f"{_URL}/0/source", json=body).status_code == 409
        assert _disk(root) == before


def test_grouped_icon_save_uses_the_inspected_page(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coscribe_pptx import inspect_page

    from ..test_deck_edit import _deck as build
    from ..test_selection_tree import _CARD, _ICON

    root = tmp_path / "workspace"
    source = _CARD.format(_ICON)
    build(root, ("01.svg", source))
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        url = f"{_URL}/0"
        assert "selection" not in client.get(f"{url}/parts", params=_PATH).json()
        parts = client.get(f"{url}/parts", params={**_PATH, "include_selection": True}).json()
        selection = parts["selection"]
        symbol = next(n for n in selection["tree"] if n["kind"] == "icon")
        engine = inspect_page(source, slide_key=parts["slide_id"])
        target = next(n for n in engine.tree if n.kind == "icon")
        assert (symbol["key"], symbol["actions"]) == (target.key, list(target.actions))
        request = {
            **_PATH,
            "version": parts["version"],
            "revision": engine.revision,
            "key": target.key,
            "action": "tint",
            "color": "#00CC11",
        }
        saved = client.put(f"{url}/icon", json=request)
        assert saved.status_code == 200 and saved.json()["key"].startswith("svg:")
        before = _snapshot(root)
        assert client.put(f"{url}/icon", json=request).status_code == 409
        assert _snapshot(root) == before

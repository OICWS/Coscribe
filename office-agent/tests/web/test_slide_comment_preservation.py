"""A comments write must not interpret an unreadable existing file as an empty discussion."""

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

import pytest

from ..test_deck_arrange import _deck
from .helpers import FakeToolCallingChatModel, _client_lg


@pytest.mark.parametrize("failure", ["damaged", "unreadable", "bad_entry", "bad_list"])
def test_failed_read_cannot_replace_slide_comments(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure: str
) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    deck = _deck(workspace)
    store = workspace / "pages" / "comments.json"
    original_deck = deck.read_bytes()
    url = "/api/threads/t_review/slides/comments"
    fields = {"path": "deck.pptx", "slide": "01-cover", "x": 0.2, "y": 0.5, "element": ""}
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        for text in ("Need legal sign-off", "Keep the original wording"):
            assert client.post(url, json={**fields, "text": text}).status_code == 200
        first = client.get(url, params={"path": "deck.pptx"}).json()[0]
        assert (
            client.post(
                f"{url}/{first['id']}/replies", json={"path": "deck.pptx", "text": "Agreed"}
            ).status_code
            == 200
        )
        healthy = store.read_bytes()
        if failure == "damaged":
            store.write_bytes(healthy + b"!")
            assert client.get(url, params={"path": "deck.pptx"}).json() == []
        elif failure in {"bad_entry", "bad_list"}:
            data = json.loads(healthy)
            if failure == "bad_list":
                data["comments"] = {"saved": data["comments"]}
            else:
                data["comments"].append({"text": "Missing id, still recoverable"})
            store.write_text(json.dumps(data), encoding="utf-8")
            readable = client.get(url, params={"path": "deck.pptx"}).json()
            assert len(readable) == (0 if failure == "bad_list" else 2)
        protected = store.read_bytes()
        with monkeypatch.context() as context:
            if failure == "unreadable":
                read = Path.read_text

                def fail_read(path: Path, *args, **kwargs):
                    if path == store:
                        raise PermissionError("Temporary read failure")
                    return read(path, *args, **kwargs)

                context.setattr(Path, "read_text", fail_read)
            response = client.post(url, json={**fields, "text": "A later remark"})
        assert response.status_code == (503 if failure == "unreadable" else 400)
        assert store.read_bytes() == protected
        store.write_bytes(healthy)
        assert client.post(url, json={**fields, "text": "A later remark"}).status_code == 200
        saved = client.get(url, params={"path": "deck.pptx"}).json()
        assert [c["text"] for c in saved] == [
            "Need legal sign-off",
            "Keep the original wording",
            "A later remark",
        ]
        assert saved[0]["replies"][0]["text"] == "Agreed"
        assert deck.read_bytes() == original_deck


def test_simultaneous_first_comments_both_survive(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    deck = _deck(workspace)
    store = workspace / "pages" / "comments.json"
    assert not store.exists()
    original_deck = deck.read_bytes()
    url = "/api/threads/t_review/slides/comments"
    fields = {"path": "deck.pptx", "slide": "01-cover", "x": 0.2, "y": 0.5, "element": ""}
    start = Barrier(2)
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:

        def post(text: str) -> str:
            start.wait(timeout=10)
            response = client.post(url, json={**fields, "text": text})
            assert response.status_code == 200
            return response.json()["id"]

        with ThreadPoolExecutor(max_workers=2) as executor:
            ids = set(executor.map(post, ["First writer", "Second writer"]))
        saved = client.get(url, params={"path": "deck.pptx"}).json()
        assert len(saved) == len(ids) == 2
        assert {c["id"] for c in saved} == ids
        assert {c["text"] for c in saved} == {"First writer", "Second writer"}
        assert deck.read_bytes() == original_deck

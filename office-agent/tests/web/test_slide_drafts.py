"""A new app with the same private state offers the edit without publishing it."""

from pathlib import Path

import pytest

from .helpers import FakeToolCallingChatModel, _client_lg


def test_private_slide_survives_restart_and_a_late_ack(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    root = tmp_path / "workspace"
    root.mkdir()
    deck = root / "plan.pptx"
    deck.write_bytes(b"saved deck")
    url = "/api/threads/t_one/slides/drafts"
    path = {"path": deck.name}
    draft = {
        "id": "217b0b33-37aa-46d8-9d8b-78418a4d11c6",
        "sequence": 2,
        "version": "original",
        "edits": [{"index": 1, "text": "<section>Private text</section>"}],
    }
    model = FakeToolCallingChatModel(responses=[])
    with _client_lg(tmp_path, monkeypatch, model) as client:
        assert client.put(url, json={**path, **draft}).json() == {"accepted": True}
        assert client.put(url, json={**path, **draft, "sequence": 1, "edits": []}).json() == {
            "accepted": False
        }
        assert deck.read_bytes() == b"saved deck"
    deck.write_bytes(b"new revision")
    with _client_lg(tmp_path, monkeypatch, model) as client:
        assert client.get(url, params=path).json() == [draft]
        assert client.get(url.replace("t_one", "t_two"), params=path).json() == []
        assert client.put(url, json={**path, **draft, "edits": []}).json() == {"accepted": True}
        assert client.put(url, json={**path, **draft}).json() == {"accepted": False}
        assert client.get(url, params=path).json() == []
        assert deck.read_bytes() == b"new revision"


def test_acknowledging_one_object_keeps_the_other_private_draft(tmp_path: Path) -> None:
    from uuid import uuid4

    from coscribe.web.doc_drafts import read_drafts, store_draft
    from coscribe.web.schemas import SlideDraftEdit, SlideDraftSave

    db, deck = tmp_path / "drafts.db", tmp_path / "plan.pptx"

    def draft(target: int) -> SlideDraftSave:
        return SlideDraftSave(
            path=deck.name,
            id=uuid4(),
            sequence=1,
            version="v1",
            edits=[SlideDraftEdit(index=0, target=target, text=f"Object {target}")],
        )

    first, second = draft(7), draft(8)
    assert store_draft(db, deck, first)
    assert store_draft(db, deck, second)
    assert store_draft(db, deck, second.model_copy(update={"edits": []}))
    assert not store_draft(db, deck, second)
    assert read_drafts(db, deck) == [first.model_dump(mode="json", exclude={"path"})]
    assert read_drafts(db, tmp_path / "other.pptx") == []

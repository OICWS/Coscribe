"""Imported Slides edits and exact history restores expose the same verified fields."""

import io
from pathlib import Path
from zipfile import ZipFile

import pytest
from coscribe_pptx import VerificationError

from tests.test_deck_native_edit import _deck, _edit, _read


def test_native_panel_receipt_follows_the_verified_text_edit(tmp_path: Path) -> None:
    deck = _deck(tmp_path)
    original = deck.read_bytes()
    saved = _edit(deck, "text", "After")
    expected = {
        "requested": ["text slide 1 shape 2"],
        "allowed_consequences": [],
        "collateral": [],
        "unverified": [],
    }
    assert saved["receipt"] == expected
    edited = deck.read_bytes()
    assert edited != original
    assert _edit(deck, "undo")["receipt"] == expected
    assert deck.read_bytes() == original
    assert _edit(deck, "redo")["receipt"] == expected
    assert deck.read_bytes() == edited


@pytest.mark.parametrize("action", ["text", "undo", "redo"])
def test_native_panel_refuses_another_change_after_comparison(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, action: str
) -> None:
    deck = _deck(tmp_path)
    if action != "text":
        _edit(deck, "text", "After")
    if action == "redo":
        _edit(deck, "undo")
    before = deck.read_bytes()
    history = _read(deck)
    write = Path.write_bytes

    def damage_page_two(path: Path, data: bytes) -> int:
        candidate = io.BytesIO()
        with ZipFile(io.BytesIO(data)) as source, ZipFile(candidate, "w") as output:
            for member in source.infolist():
                value = source.read(member)
                if member.filename == "ppt/slides/slide2.xml":
                    assert b"Unrelated" in value
                    value = value.replace(b"Unrelated", b"Lost")
                output.writestr(member, value)
        return write(path, candidate.getvalue())

    with monkeypatch.context() as patch:
        patch.setattr(Path, "write_bytes", damage_page_two)
        with pytest.raises(VerificationError):
            _edit(deck, action, "After")
    assert deck.read_bytes() == before
    assert _read(deck) == history
    assert _edit(deck, action, "After")["receipt"]["requested"] == ["text slide 1 shape 2"]

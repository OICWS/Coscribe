"""The title receipt, PPTX, editable pages and undo copy must describe one revision."""

import json
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

import pytest
from PIL import Image

from coscribe.tools.office.pptx import DeckChangedError, SectionError, save_slide, slide_parts
from coscribe.tools.office.pptx.engine.panel_check import PanelCheck

from .test_deck_edit import _deck
from .test_deck_edit_safety import _snapshot
from .test_deck_package import _change as external_change
from .test_local_slide_title import _OTHER, _TITLE, _change


def _damage(candidate: Path, fault: str) -> None:
    pages = candidate.parent / "pages"
    if fault == "source":
        (pages / "02.svg").write_bytes(b"<svg/>")
    elif fault == "history":
        history = pages / ".history"
        log = json.loads((history / "states.json").read_bytes())
        current = history / log["states"][log["at"]]["dir"]
        (current / "01.svg").write_bytes(b"<svg/>")
    elif fault == "history-inputs":
        path = pages / ".history/states.json"
        log = json.loads(path.read_bytes())
        log["states"][log["at"]]["pictures"] = {}
        path.write_text(json.dumps(log), encoding="utf-8")
    elif fault == "identity":
        path = pages / "build.json"
        record = json.loads(path.read_bytes())
        ids = record["slide_ids"]
        ids["01"], ids["02"] = ids["02"], ids["01"]
        path.write_text(json.dumps(record), encoding="utf-8")
    elif fault == "package":
        with ZipFile(candidate, "a") as package:
            package.writestr("ppt/notesSlides/notesSlide1.xml", b"unrequested")
    else:
        raise AssertionError(fault)


@pytest.mark.parametrize(
    "fault", ["source", "history", "history-inputs", "identity", "package", "image", "deck"]
)
def test_damage_after_scope_check_cannot_reach_publication(tmp_path: Path, fault: str) -> None:
    deck = _deck(tmp_path, ("01.svg", _TITLE), ("02.svg", _OTHER))
    request = _change(deck)
    before = _snapshot(tmp_path)
    verify = PanelCheck.verify

    def intervene(check, candidate):
        receipt = verify(check, candidate)
        assert receipt["requested"] == ["text slide 1 object title"]
        if fault == "image":
            photo = tmp_path / "pages/assets/photo.png"
            Image.new("RGB", (96, 44), "red").save(photo)
            before[photo.relative_to(tmp_path)] = photo.read_bytes()
        elif fault == "deck":
            external_change(deck, "size")
            before[Path("deck.pptx")] = deck.read_bytes()
        else:
            _damage(candidate, fault)
        return receipt

    with patch.object(PanelCheck, "verify", intervene):
        with pytest.raises(DeckChangedError if fault == "deck" else SectionError):
            save_slide(deck, 0, **request)
    assert _snapshot(tmp_path) == before
    if fault not in {"image", "deck"}:
        # The same draft can still be applied to the unchanged revision.
        save_slide(deck, 0, **request)
        assert "Bravo" in slide_parts(deck, 0, tmp_path)["source"]

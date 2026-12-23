"""One missing, unedited PNG is reproducible from its own verified slide."""

import base64
import json
from pathlib import Path

import pytest
from PIL import Image

from coscribe.tools.office.pptx import (
    SectionError,
    save_slide,
    slide_parts,
    slide_svg,
    step_history,
)
from coscribe.tools.office.pptx.engine import build_deck

from .test_deck_edit_safety import _snapshot
from .test_local_slide_title import _OTHER, _TITLE, _change, _parts


def _build(root: Path) -> tuple[Path, Path]:
    pages = root / "pages"
    pages.mkdir()
    (pages / "01.svg").write_text(_TITLE, encoding="utf-8")
    (pages / "02.svg").write_text(_OTHER.replace("assets/photo.png", "icon.png"), encoding="utf-8")
    icon = pages / "icon.png"
    Image.new("RGB", (90, 90), "blue").save(icon)
    deck = root / "deck.pptx"
    assert build_deck(pages, deck, resource_root=root).ok
    return deck, icon


def test_missing_neighbour_round_trips_without_recreating_the_source_file(tmp_path: Path) -> None:
    deck, icon = _build(tmp_path)
    before = _parts(deck)
    photo = base64.b64encode(icon.read_bytes()).decode()
    source = (icon.parent / "02.svg").read_bytes()
    icon.unlink()
    result = save_slide(deck, 0, **_change(deck))
    assert result["name"] == "01.svg"
    assert result["receipt"]["requested"] == ["text slide 1 object title"]
    assert not result["receipt"]["collateral"]
    after = _parts(deck)
    assert before.keys() == after.keys()
    assert [name for name in before if before[name] != after[name]] == ["ppt/slides/slide1.xml"]
    assert photo in slide_svg(deck, 1, tmp_path)
    picture = slide_parts(deck, 1, tmp_path)["parts"][0]["picture"]
    assert photo.encode() in base64.b64decode(picture.split(",", 1)[1])
    assert "Bravo" in slide_parts(deck, 0, tmp_path, bind_objects=True)["source"]
    step_history(deck, -1, resource_root=tmp_path)
    assert _parts(deck) == before
    step_history(deck, 1, resource_root=tmp_path)
    assert _parts(deck) == after
    assert build_deck(icon.parent, deck, resource_root=tmp_path).ok
    assert _parts(deck) == after
    assert (icon.parent / "02.svg").read_bytes() == source
    assert not icon.exists()


@pytest.mark.parametrize("damage", ["legacy", "wrong-page", "replacement", "failed-build"])
def test_missing_neighbour_needs_its_own_original_proof(tmp_path: Path, damage: str) -> None:
    deck, icon = _build(tmp_path)
    path = icon.parent / "build.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    icon.unlink()
    if damage == "replacement":
        Image.new("RGB", (90, 90), "red").save(icon)
    elif damage == "failed-build":
        manifest["failing_builds"] = 1
    else:
        proof = manifest["pages"][1].pop("picture_inputs", {})
        if damage == "wrong-page":
            manifest["pages"][0]["picture_inputs"] = proof
    path.write_text(json.dumps(manifest), encoding="utf-8")
    request = _change(deck)
    before = _snapshot(tmp_path)
    with pytest.raises(SectionError) as error:
        save_slide(deck, 0, **request)
    if damage in {"legacy", "wrong-page"}:
        assert "slide 2" in str(error.value.user_message)
        assert "icon.png" not in str(error.value.user_message)
    assert _snapshot(tmp_path) == before


def test_rebuild_with_retained_picture_cannot_publish_collateral(tmp_path: Path) -> None:
    deck, icon = _build(tmp_path)
    icon.unlink()
    save_slide(deck, 0, **_change(deck))
    before = _snapshot(tmp_path)

    def unexpected_edit(prs):
        prs.slides[0].shapes.title.text = "Unexpected"

    with pytest.raises(SectionError):
        build_deck(icon.parent, deck, resource_root=tmp_path, before_save=unexpected_edit)
    assert _snapshot(tmp_path) == before

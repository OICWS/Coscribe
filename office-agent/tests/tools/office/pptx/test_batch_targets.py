"""Several text or shape targets share a single deck save."""

import json
from pathlib import Path
from typing import Any

import pytest
from pptx import Presentation
from pptx.presentation import Presentation as Deck

from .helpers import _tools_by_name


@pytest.mark.parametrize(
    "tool, edits",
    [
        (
            "EditSlideText",
            [
                {"slide": 1, "title": "Launch"},
                {"slide": 2, "find": "Before", "replace": "After"},
            ],
        ),
        (
            "EditShape",
            [
                {"slide": 1, "shape_index": "0", "rotation": 45},
                {"slide": 2, "shape_index": 1, "fill_color": "00ff00"},
            ],
        ),
    ],
)
def test_multiple_targets_save_once_or_not_at_all(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, tool: str, edits: list[dict[str, Any]]
) -> None:
    monkeypatch.setattr("shutil.which", lambda name: None)
    deck = Presentation()
    for _ in range(2):
        slide = deck.slides.add_slide(deck.slide_layouts[1])
        slide.shapes.title.text = "Before"
    path = tmp_path / "deck.pptx"
    deck.save(str(path))
    original = path.read_bytes()
    save = Deck.save
    saves = []

    def record_save(self: Deck, name: str) -> None:
        saves.append(name)
        save(self, name)

    monkeypatch.setattr(Deck, "save", record_save)
    edit = _tools_by_name(tmp_path)[tool]
    bad = (
        {"slide": 2, "find": "absent", "replace": "X"}
        if tool == "EditSlideText"
        else {"slide": 2, "shape_index": 99, "rotation": 90}
    )
    with pytest.raises(ValueError, match=r"edits\[1\]"):
        edit(path=path.name, edits=json.dumps([edits[0], bad]))
    assert not saves and path.read_bytes() == original
    result = edit(path=path.name, edits=json.dumps(edits))
    assert len(saves) == 1
    staged = Path(saves[0])
    assert staged.parent == path.parent and staged != path and not staged.exists()
    assert result["edited"] == 2
    first, second = result["edits"]
    assert (first["slide"], second["slide"]) == (1, 2)
    saved = Presentation(str(path))
    if tool == "EditSlideText":
        assert first["written"] == {"title": "Launch"}
        assert second["written"] == {"replace": "After"}
        assert [s.shapes.title.text for s in saved.slides] == ["Launch", "After"]
    else:
        assert first["written"] == {"rotation": 45}
        assert second["written"] == {"fill_color": "00FF00"}
        assert saved.slides[0].shapes[0].rotation == 45
        assert str(saved.slides[1].shapes[1].fill.fore_color.rgb) == "00FF00"


def test_invalid_second_fill_leaves_the_first_shape_untouched(tmp_path: Path) -> None:
    from coscribe.tools.office.pptx.shape_tools import ShapeToolsMixin

    deck = Presentation()
    deck.slides.add_slide(deck.slide_layouts[1])
    path = tmp_path / "deck.pptx"
    deck.save(str(path))
    original = path.read_bytes()
    edits = [
        {"slide": 1, "shape_index": 0, "fill_color": "00FF00"},
        {"slide": 1, "shape_index": 1, "fill_color": "green"},
    ]
    with pytest.raises(ValueError, match=r"edits\[1\].*fill_color.*6-hex-digit"):
        ShapeToolsMixin(tmp_path).edit_pptx_shape(path.name, edits=json.dumps(edits))
    assert path.read_bytes() == original

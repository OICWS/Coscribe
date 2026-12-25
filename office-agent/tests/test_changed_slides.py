"""The slides an edit changed come back as one picture with the preview."""

import base64
import json
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from zipfile import ZipFile

import pytest
from langchain_core.messages import ToolMessage
from PIL import Image
from pptx import Presentation

from coscribe.runtime_lg.messages import pictures_as_user_message, tool_result_value
from coscribe.runtime_lg.picture_sight import UNASKED_PICTURE, sees_pictures
from coscribe.tools import _thumbnail
from coscribe.tools._changed_slides import began_as, changed_slides, were_shown
from coscribe.tools._read_every_format import PreviewHandles
from coscribe.tools._revisions import checks_for_turn
from coscribe.tools.office.pptx.toolkit import PresentationToolkit


def _deck(path: Path, slides: int = 4) -> bytes:
    deck = Presentation()
    for number in range(1, slides + 1):
        deck.slides.add_slide(deck.slide_layouts[5]).shapes.title.text = f"Title {number}"
    deck.save(str(path))
    return path.read_bytes()


def _retitle(path: Path, *numbers: int) -> None:
    deck = Presentation(str(path))
    for number in numbers:
        deck.slides[number - 1].shapes.title.text += " new"
    deck.save(str(path))


def test_only_the_slides_an_edit_changed_count_and_only_until_shown(tmp_path: Path) -> None:
    path = tmp_path / "d.pptx"
    before = _deck(path)
    with checks_for_turn():
        assert changed_slides(path) == []
        began_as(path, before)
        assert changed_slides(path) == []
        _retitle(path, 2, 4)
        began_as(path, path.read_bytes())
        assert changed_slides(path) == [2, 4]
        were_shown(path, [2])
        assert changed_slides(path) == [4]
        _retitle(path, 2)
        assert changed_slides(path) == [2, 4]
    assert changed_slides(path) == []


def test_a_moved_slide_is_not_a_changed_one_and_notes_are_not_drawn(tmp_path: Path) -> None:
    path = tmp_path / "d.pptx"
    before = _deck(path)
    with checks_for_turn():
        began_as(path, before)
        deck = Presentation(str(path))
        order = deck.slides._sldIdLst
        order.insert(0, order[3])
        deck.slides[1].notes_slide.notes_text_frame.text = "Say hello"
        deck.slides.add_slide(deck.slide_layouts[6])
        deck.save(str(path))
        assert changed_slides(path) == [5]


def test_a_change_of_the_master_shows_on_every_slide(tmp_path: Path) -> None:
    path = tmp_path / "d.pptx"
    before = _deck(path)
    with checks_for_turn():
        began_as(path, before)
        deck = Presentation(str(path))
        deck.slide_master.shapes[0].left = 0
        deck.save(str(path))
        assert changed_slides(path) == [1, 2, 3, 4]


def test_a_damaged_deck_has_no_list(tmp_path: Path) -> None:
    path = tmp_path / "d.pptx"
    before = _deck(path)
    with checks_for_turn():
        began_as(path, before)
        path.write_bytes(before[:500])
        assert changed_slides(path) == []
        with ZipFile(path, "w") as package:
            package.writestr("ppt/presentation.xml", "<p>")
        assert changed_slides(path) == []


@pytest.fixture
def drawn(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> list[int]:
    """No office program: each page a plain picture. Lists how many pages were asked for."""
    asked: list[int] = []

    def previews(path: Path, state: Path, max_pages: int = 8, layout: Any = None) -> Any:
        asked.append(max_pages)
        folder = state / "previews"
        folder.mkdir(parents=True, exist_ok=True)
        names = [f"{n}-{len(asked)}.png" for n in range(1, min(max_pages, 12) + 1)]
        for name in names:
            Image.new("RGB", (1333, 750), "white").save(folder / name)
        return names, None

    monkeypatch.setattr(_thumbnail, "render_all_page_previews", previews)
    return asked


def _look(tmp_path: Path, name: str = "d.pptx") -> Any:
    kit = PresentationToolkit(tmp_path, state_dir=tmp_path / "state")
    return PreviewHandles().bind(kit.render_pptx_preview)(name)


def _size(result: Any) -> tuple[int, int]:
    url = result[1]["image_url"]["url"]
    with Image.open(BytesIO(base64.b64decode(url.split(",", 1)[1]))) as picture:
        return picture.size


def test_the_preview_after_an_edit_brings_the_picture(tmp_path: Path, drawn: list[int]) -> None:
    path = tmp_path / "d.pptx"
    before = _deck(path, 12)
    with checks_for_turn():
        assert isinstance(_look(tmp_path), dict)
        began_as(path, before)
        _retitle(path, 2, 11)
        result = _look(tmp_path)
        said = tool_result_value(result)
        assert "(2, 11)" in said["picture"] and said["pictures"] == 1
        assert result[1][UNASKED_PICTURE] is True
        assert "previews" not in said and "_look" not in said and "drawn" not in said
        # Slide 11 was drawn for the picture; the rest of the result keeps its eight slides.
        assert drawn[-1] == 11 and len(said["preview_paths"]) == 8
        assert 1500 < _size(result)[0] <= 1568
        assert isinstance(_look(tmp_path), dict)
        _retitle(path, 3)
        assert "(3)" in tool_result_value(_look(tmp_path))["picture"]


def test_more_slides_than_fit_are_named_and_come_next(tmp_path: Path, drawn: list[int]) -> None:
    path = tmp_path / "d.pptx"
    before = _deck(path, 12)
    with checks_for_turn():
        began_as(path, before)
        _retitle(path, *range(1, 13))
        first = _look(tmp_path)
        assert "Changed too: 10, 11, 12;" in tool_result_value(first)["picture"]
        assert _size(first)[0] <= 1568
        assert "(10, 11, 12)" in tool_result_value(_look(tmp_path))["picture"]


def _model(kind: str, name: str, **more: Any) -> Any:
    return type(kind, (SimpleNamespace,), {})(model_name=name, **more)


@pytest.mark.parametrize(
    ("model", "sees"),
    [
        (_model("ChatOpenAI", "gpt-5.4"), True),
        (_model("ChatOpenAI", "gpt-5.4", openai_api_base="http://localhost:11434/v1"), False),
        (_model("ChatOpenAI", "glm-4.6", openai_api_base="https://opencode.ai/zen/v1"), False),
        (_model("Other", "x", profile={"image_inputs": True}), True),
        (_model("Other", "x"), False),
        (None, False),
    ],
)
def test_only_a_model_known_to_read_pictures_gets_one_unasked(model: Any, sees: bool) -> None:
    assert sees_pictures(model) is sees
    picture = {"type": "image_url", "image_url": {"url": "data:image/png;base64,AA=="}}
    text = {"type": "text", "text": json.dumps({"path": "d.pptx"})}
    message = ToolMessage([text, {**picture, UNASKED_PICTURE: True}], tool_call_id="1")
    asked = ToolMessage([text, picture], tool_call_id="2")
    sent, _ = pictures_as_user_message([message, asked], model)
    assert UNASKED_PICTURE not in str(sent) and UNASKED_PICTURE in str(message.content)
    pictures = [b for b in sent[-1].content if b["type"] == "image_url"]
    assert len(pictures) == (2 if sees else 1)

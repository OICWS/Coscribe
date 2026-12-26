"""ViewImage: a picture file reaches the model as a picture it reads itself."""

from __future__ import annotations

import base64
import json
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image

from coscribe.conversation import look_image
from coscribe.conversation.page_tools import build_page_tools
from coscribe.needs_permission import NeedsPermission
from coscribe.tools import WorkspaceScope, _thumbnail, build_file_tools


def _tools(root: Path, state: Path | None = None) -> dict[str, object]:
    tools = [
        *build_file_tools(root),
        *build_page_tools(lambda: WorkspaceScope(root), state, "chat"),
    ]
    return {tool.__name__: tool for tool in tools}


def _picture(block: dict[str, object]) -> Image.Image:
    url = block["image_url"]["url"]  # type: ignore[index]
    assert url.startswith("data:image/png;base64,")
    return Image.open(BytesIO(base64.b64decode(url.split(",", 1)[1])))


def test_a_large_scan_is_shown_shrunk_with_its_real_size(tmp_path: Path):
    Image.new("RGB", (3000, 1500), "orange").save(tmp_path / "scan.jpg")

    note, picture = _tools(tmp_path)["ViewImage"]("scan.jpg")

    assert json.loads(note["text"]) == {
        "path": "scan.jpg",
        "size": "3000x1500",
        "shown": "1568x784",
    }
    assert _picture(picture).size == (1568, 784)


def test_a_phone_photo_is_shown_the_right_way_up(tmp_path: Path):
    photo = Image.new("RGB", (40, 20), "white")
    exif = photo.getexif()
    exif[0x0112] = 6  # stored sideways: turn 90 degrees clockwise to view
    photo.save(tmp_path / "photo.jpg", exif=exif)

    _, picture = _tools(tmp_path)["ViewImage"]("photo.jpg")

    assert _picture(picture).size == (20, 40)


def test_a_preview_a_render_tool_returned_opens_by_its_name(tmp_path: Path):
    state = tmp_path / "state"
    workspace = tmp_path / "workspace"
    scope = WorkspaceScope(workspace)
    deck = workspace / "deck.pptx"
    deck.touch()
    png = BytesIO()
    Image.new("RGBA", (64, 36), (255, 0, 0, 128)).save(png, format="PNG")
    with WorkspaceScope.track_extra_folders([], preview_owner=("chat", lambda: scope)):
        name = _thumbnail._publish(state, png.getvalue(), {deck})

    note, picture = _tools(workspace, state)["ViewImage"](name)

    assert json.loads(note["text"])["path"] == name
    assert _picture(picture).mode == "RGBA"


def test_a_palette_picture_keeps_its_transparency(tmp_path: Path):
    logo = Image.new("P", (8, 8), 0)
    logo.putpalette([255, 255, 255, 0, 0, 0])
    logo.putpixel((0, 0), 1)
    logo.save(tmp_path / "logo.png", transparency=0)

    _, picture = _tools(tmp_path)["ViewImage"]("logo.png")

    shown = _picture(picture)
    assert shown.mode == "RGBA"
    assert shown.getpixel((4, 4))[3] == 0
    assert shown.getpixel((0, 0))[3] == 255


def test_what_is_not_a_picture_is_refused(tmp_path: Path):
    (tmp_path / "notes.txt").write_text("hello", encoding="utf-8")
    (tmp_path / "fake.png").write_bytes(b"not a picture")
    look = _tools(tmp_path)["ViewImage"]

    with pytest.raises(ValueError, match="is not a picture"):
        look("notes.txt")
    with pytest.raises(ValueError, match="could not be opened as a picture"):
        look("fake.png")
    with pytest.raises(ValueError, match="does not exist"):
        look("missing.png")


def test_a_picture_outside_the_workspace_asks_the_person_first(tmp_path: Path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    Image.new("RGB", (4, 4)).save(tmp_path / "outside.png")

    with pytest.raises(NeedsPermission):
        _tools(workspace)["ViewImage"]("../outside.png")


def test_read_file_on_a_picture_points_to_look_at_image(tmp_path: Path):
    Image.new("RGB", (4, 4)).save(tmp_path / "chart.png")

    with pytest.raises(ValueError, match="ViewImage"):
        _tools(tmp_path)["Read"]("chart.png")


def test_a_picture_too_large_in_pixels_is_refused(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(look_image, "_MAX_PIXELS", 100)
    Image.new("RGB", (20, 20)).save(tmp_path / "big.png")

    with pytest.raises(ValueError, match="too large"):
        look_image.image_blocks(tmp_path / "big.png", "big.png")


def test_a_managed_picture_is_decoded_from_its_verified_bytes_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from unittest.mock import patch

    scope = WorkspaceScope(tmp_path / "workspace")
    source = scope.root / "deck.pptx"
    source.touch()
    png = BytesIO()
    Image.new("RGBA", (34, 12), (9, 7, 5, 128)).save(png, format="PNG")
    with WorkspaceScope.track_extra_folders([], preview_owner=("chat", lambda: scope)):
        name = _thumbnail._publish(tmp_path, png.getvalue(), {source})
    read = Image.open

    def memory_only(file, *args, **kwargs):
        assert isinstance(file, BytesIO)
        return read(file, *args, **kwargs)

    monkeypatch.setattr(Image, "open", memory_only)
    with patch.object(_thumbnail._Preview, "read", return_value=png.getvalue()) as verified:
        _, image = _tools(scope.root, tmp_path)["ViewImage"](name)
        verified.assert_called_once()
    assert _picture(image).getpixel((0, 0)) == (9, 7, 5, 128)

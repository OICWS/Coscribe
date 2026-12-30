"""The file tools hand a rendered page to ViewImage by its managed name."""

from collections.abc import Iterator
from io import BytesIO
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
from docx import Document
from pptx import Presentation
from pypdf import PdfWriter

from coscribe.conversation.page_tools import build_page_tools
from coscribe.tools import (
    WorkspaceScope,
    _office_com,
    _thumbnail,
    build_document_tools,
    build_file_tools,
    build_presentation_tools,
    document_files,
)


@pytest.fixture(autouse=True)
def _owner(tmp_path: Path) -> Iterator[None]:
    with WorkspaceScope.track_extra_folders(
        [], preview_owner=("chat", lambda: WorkspaceScope(tmp_path / "workspace"))
    ):
        yield


def _tools(root: Path, state: Path) -> dict[str, Any]:
    office = build_document_tools(root, state_dir=state) + build_presentation_tools(
        root, state_dir=state
    )
    tools = build_file_tools(root, office_tools=office)
    tools += build_page_tools(lambda: WorkspaceScope(root), state, "chat")
    return {tool.__name__: tool for tool in tools}


def _office(source: Path, destination: Path, fmt: str, timeout: float) -> str:
    pdf = PdfWriter()
    for _ in range(2 if source.suffix == ".pptx" else 1):
        pdf.add_blank_page(144, 90)
    pdf.write(destination)
    return "test Office"


def _check(tools: dict[str, Any], result: dict[str, Any], names: list[str]) -> None:
    assert result["previews"] == [
        {"type": "preview", "handle": name, "tool": "ViewImage"} for name in names
    ]
    for preview in result["previews"]:
        handle = preview["handle"]
        hint = tools["Read"](path=handle)
        assert "preview" in hint and "ViewImage" in hint and handle in hint
        _, image = tools[preview["tool"]](path=handle)
        assert image["type"] == "image_url"


def test_meeting_card_thumbnail_is_a_preview_for_view_image(tmp_path: Path) -> None:
    root, state = tmp_path / "workspace", tmp_path / "state"
    tools = _tools(root, state)
    with patch.object(_office_com, "convert", _office):
        result = tools["WriteDocument"](
            path="room-handoff.docx",
            content=(
                "# 会议室交接卡\n\n| 项目 | 状态 |\n| --- | --- |\n"
                "| 投影仪 | 已测试 |\n| 白板笔 | 剩 2 支 |\n| 门卡 | 交给前台 |"
            ),
        )
    assert Document(root / result["path"]).tables[0].cell(3, 1).text == "交给前台"
    _check(tools, result, [result["preview_path"]])


def test_every_slide_gets_a_handle_and_review_work_keeps_its_csv(tmp_path: Path) -> None:
    root, state = tmp_path / "workspace", tmp_path / "state"
    tools = _tools(root, state)
    deck = Presentation()
    for _ in range(2):
        deck.slides.add_slide(deck.slide_layouts[6])
    deck.save(root / "review.pptx")
    with patch.object(_office_com, "convert", _office):
        result = tools["PreviewSlides"](path="review.pptx")
    names = result["preview_paths"]
    assert len(names) == 2 and result["preview_paths_csv"] == ",".join(names)
    # The deck is offered as one sheet to look at; each slide's own handle still opens.
    sheets = result["contact_sheets"]
    assert len(sheets) == 1
    for name in [*names, *sheets]:
        assert (state / "previews" / (name + ".json")).is_file()
    _check(tools, result, sheets)
    for name in names:
        assert "ViewImage" in tools["Read"](path=name)
    with pytest.raises(ValueError, match="File does not exist"):
        tools["Read"]("missing.png")
    (root / names[0]).touch()
    with pytest.raises(ValueError, match="is a picture"):
        tools["Read"](names[0])


def test_contact_sheets_hold_nine_numbered_slides_within_the_view_size(tmp_path: Path) -> None:
    from PIL import Image

    from coscribe.tools._thumbnail import contact_sheets

    previews = tmp_path / "previews"
    previews.mkdir()
    names = []
    for index in range(10):
        image = BytesIO()
        Image.new("RGB", (1920, 1080), (index * 20, 90, 160)).save(image, format="PNG")
        source = WorkspaceScope(tmp_path / "workspace").root / f"page{index}.svg"
        source.touch()
        names.append(_thumbnail._publish(tmp_path, image.getvalue(), {source}))

    sheets = contact_sheets(names, tmp_path)

    assert len(sheets) == 2
    with Image.open(previews / sheets[0]) as first, Image.open(previews / sheets[1]) as last:
        assert max(first.size) <= 1568 and first.width > first.height
        # The tenth slide alone on the second sheet, at the top left, in its own colour.
        assert last.width < first.width and last.height < first.height
        assert last.getpixel((100, 100)) == (180, 90, 160)
    assert contact_sheets([], tmp_path) == []
    assert contact_sheets(["missing.png"], tmp_path) == []


def test_a_record_with_missing_or_changed_identity_is_not_opened(tmp_path: Path) -> None:
    import json

    state = tmp_path / "state"
    scope = WorkspaceScope(tmp_path / "workspace")
    sources = {scope.root / "first.svg", scope.root / "second.svg"}
    for source in sources:
        source.touch()
    name = _thumbnail._publish(state, b"synthetic", sources)
    image = state / "previews" / name
    record = image.with_suffix(".png.json")
    original = json.loads(record.read_text(encoding="utf-8"))
    assert sorted(map(str, sources)) == original["sources"]
    assert set(original) == {"version", "owner", "id", "sources", "sha256"}
    view = _tools(scope.root, state)["ViewImage"]
    with patch.object(_thumbnail._Preview, "read") as reader:
        for value in [
            "{",
            "{}",
            json.dumps({**original, "owner": None}),
            json.dumps({**original, "owner": "other"}),
            json.dumps({**original, "sources": original["sources"][:1]}),
            json.dumps({**original, "sources": ["first.svg"]}),
        ]:
            record.write_text(value, encoding="utf-8")
            with pytest.raises(ValueError, match="File does not exist"):
                view(path=name)
        record.write_text(json.dumps(original), encoding="utf-8")
        other = build_page_tools(lambda: scope, state, "other")[1]
        with pytest.raises(ValueError, match="File does not exist"):
            other(path=name)
        reader.assert_not_called()
    image.write_bytes(b"another synthetic image")
    with pytest.raises(PermissionError):
        document_files.preview_bytes(state, [name], lambda _: scope)
    assert image.is_file() and record.is_file()


def test_failed_record_publication_does_not_advertise_a_preview(tmp_path: Path) -> None:
    scope = WorkspaceScope(tmp_path / "workspace")
    source = scope.root / "blank.pdf"
    source.touch()
    with patch.object(_thumbnail, "write_state", side_effect=OSError):
        with pytest.raises(OSError):
            _thumbnail._publish(tmp_path, b"synthetic", {source})
    assert not list((tmp_path / "previews").iterdir())
    assert source.is_file()


async def test_approval_and_pdf_layout_keep_the_original_deck_as_source(tmp_path: Path) -> None:
    import json

    from coscribe.conversation.edit_preview import build_document_edit_preview
    from coscribe.tools.office.pptx.toolkit import PresentationToolkit

    scope = WorkspaceScope(tmp_path / "workspace")
    state = tmp_path / "state"
    path = scope.root / "report.pptx"
    deck = Presentation()
    deck.slides.add_slide(deck.slide_layouts[5]).shapes.title.text = "First"
    deck.save(path)
    original = path.read_bytes()
    with patch.object(_office_com, "convert", _office):
        before, after = await build_document_edit_preview(
            "EditSlideText",
            {"path": path.name, "slide": 1, "find": "First", "replace": "Second"},
            scope.root,
            [],
            [],
            state,
        )
        layout = PresentationToolkit(scope.root, state_dir=state)._check_and_preview(path)
    assert path.read_bytes() == original
    for name in (before, after, layout["preview_path"]):
        assert isinstance(name, str)
        record = state / "previews" / (name + ".json")
        assert json.loads(record.read_text(encoding="utf-8"))["sources"] == [str(path)]
        (png,) = document_files.preview_bytes(state, [name], lambda _: scope)
        assert png.startswith(b"\x89PNG")


def test_unselected_deck_never_reaches_a_renderer(tmp_path: Path) -> None:
    from coscribe.tools.office.pptx import toolkit_base

    state = tmp_path / "state"
    scope = WorkspaceScope(tmp_path / "workspace")
    source = tmp_path / "other.pptx"
    source.touch()
    with patch.object(_thumbnail, "_draw") as draw:
        name, reason = _thumbnail.render_thumbnail(source, state)
        assert name is None and reason
        draw.assert_not_called()
    with patch.object(toolkit_base, "lay_out_as_pdf") as render:
        kit = toolkit_base.ToolkitBase(scope.root, state_dir=state)
        assert kit._check_and_preview(source)["preview_path"] is None
        render.assert_not_called()
    assert not (state / "previews").exists()

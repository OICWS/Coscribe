"""The file tools hand a rendered page to ViewImage by its managed name."""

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
    build_document_tools,
    build_file_tools,
    build_presentation_tools,
)


def _tools(root: Path, state: Path) -> dict[str, Any]:
    office = build_document_tools(root, state_dir=state) + build_presentation_tools(
        root, state_dir=state
    )
    tools = build_file_tools(root, office_tools=office)
    tools += build_page_tools(lambda: WorkspaceScope(root), state)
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
    _check(tools, result, names)
    with pytest.raises(ValueError, match="File does not exist"):
        tools["Read"]("missing.png")
    (root / names[0]).touch()
    with pytest.raises(ValueError, match="is a picture"):
        tools["Read"](names[0])

"""Checks of the shipping packet and regional chart deck from #1539."""

import json
import os
from pathlib import Path
from unittest.mock import patch

import pytest
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.util import Inches
from pypdf import PdfWriter
from pypdf.annotations import Highlight, Link, Text
from pypdf.generic import ArrayObject, NumberObject

from coscribe.tools import (
    WorkspaceScope,
    _check_document,
    _office_com,
    _thumbnail,
    build_convert_tools,
)
from coscribe.tools.office.pptx import PresentationToolkit


def _packet(path: Path, note: str = "Ship A") -> None:
    packet = PdfWriter()
    for index in range(3):
        packet.add_blank_page(595, 842)
        packet.add_outline_item(title=f"Page {index + 1}", page_number=index)
    packet.pages[1].rotate(90)
    rect = (10, 20, 80, 40)
    points = ArrayObject(map(NumberObject, (10, 40, 80, 40, 10, 20, 80, 20)))
    packet.add_annotation(0, Link(rect=rect, target_page_index=2))
    packet.add_annotation(1, Text(rect=rect, text=note))
    packet.add_annotation(1, Highlight(rect=rect, quad_points=points))
    packet.write(path)


@pytest.fixture
def deck(tmp_path: Path) -> Path:
    path = tmp_path / "regional-chart-review.pptx"
    slides = Presentation()
    for _ in range(3):
        slides.slides.add_slide(slides.slide_layouts[6])
    data = CategoryChartData()
    data.categories = [f"Regional-site-{n:08}" for n in range(5)]
    data.add_series("Orders", (5, 9, 12, 8, 3))
    slides.slides[-1].shapes.add_chart(
        XL_CHART_TYPE.BAR_CLUSTERED, 0, 0, Inches(9), Inches(6), data
    )
    slides.save(path)
    return path


def _office(source: Path, destination: Path, fmt: str, timeout: float) -> str:
    _packet(destination)
    return "test Office"


def test_check_document_reuses_only_unchanged_bytes_in_this_turn(tmp_path: Path) -> None:
    packet = tmp_path / "shipping-packet-rotated.pdf"
    _packet(packet)
    before = packet.stat()
    _, check, _ = build_convert_tools(tmp_path, state_dir=None)
    with patch.object(
        _check_document, "counted_page_findings", wraps=_check_document.counted_page_findings
    ) as layout:
        with WorkspaceScope.track_extra_folders([]):
            first = check(packet.name)
            assert first["pages"] == 3
            hit = check(packet.name)
            assert hit.pop("reuse_note").startswith("unchanged since your check at ")
            assert hit == first and layout.call_count == 1
            _packet(packet, "Ship B")
            os.utime(packet, ns=(before.st_atime_ns, before.st_mtime_ns))
            assert packet.stat().st_size == before.st_size
            assert "reuse_note" not in check(packet.name)
            assert layout.call_count == 2
        with WorkspaceScope.track_extra_folders([]):
            assert "reuse_note" not in check(packet.name)
            assert layout.call_count == 3


def test_chart_expectations_and_revoked_access_cannot_hit_an_old_check(deck: Path) -> None:
    folders = [deck.parent]
    _, check, _ = build_convert_tools(deck.parent / "chat", extra_readable=folders, state_dir=None)
    target = dict(
        slide=3,
        shape=2,
        chart="ppt/charts/chart1.xml",
        workbook="ppt/embeddings/Microsoft_Excel_Sheet1.xlsx",
        series=1,
        role="val",
        formula="Sheet1!$B$2:$B$6",
        values=[5, 9, 12, 8, 3],
    )
    with WorkspaceScope.track_extra_folders(folders):
        assert check(str(deck))["charts"][0]["target"] == "not supplied"
        result = check(str(deck), expected_charts=json.dumps([target]))
        assert result["charts"][0]["target"] == "matched"
        assert "reuse_note" in check(str(deck))
        folders.clear()
        with pytest.raises(PermissionError):
            check(str(deck))


def test_preview_reuses_matching_request_and_intact_images_only(deck: Path) -> None:
    state = deck.parent / "state"
    preview = PresentationToolkit(deck.parent, state_dir=state).render_pptx_preview
    with (
        WorkspaceScope.track_extra_folders([]),
        patch.object(_office_com, "convert", wraps=_office) as office,
    ):
        first = preview(deck.name, max_slides=2)
        hit = preview(deck.name, max_slides=2)
        assert hit.pop("reuse_note").startswith("unchanged since your check at ")
        assert hit == first and office.call_count == 1
        assert len(preview(deck.name, max_slides=1)["preview_paths"]) == 1
        assert office.call_count == 2
        (state / "previews" / first["preview_paths"][0]).unlink()
        assert "reuse_note" not in preview(deck.name, max_slides=2)
        assert office.call_count == 3
        slides = Presentation(deck)
        slides.core_properties.title = "Updated"
        slides.save(deck)
        assert "reuse_note" not in preview(deck.name, max_slides=2)
        assert office.call_count == 4


def test_incomplete_checks_and_skipped_previews_can_be_retried(deck: Path) -> None:
    state = deck.parent / "state"
    _, check, _ = build_convert_tools(deck.parent, state_dir=state)
    preview = PresentationToolkit(deck.parent, state_dir=state).render_pptx_preview
    with WorkspaceScope.track_extra_folders([]):
        with patch.object(_check_document, "check_file", side_effect=OSError):
            assert "slides" in check(deck.name)["not_checked"]
        assert check(deck.name)["not_checked"] == {}
        with patch.object(_thumbnail, "lay_out_as_pdf", return_value=None):
            assert preview(deck.name)["preview_skipped_reason"]
        with patch.object(_office_com, "convert", wraps=_office):
            assert len(preview(deck.name)["preview_paths"]) == 3


def test_conversion_reuses_only_its_own_unchanged_output(deck: Path) -> None:
    convert, _, _ = build_convert_tools(deck.parent, state_dir=None)
    pdf = deck.with_suffix(".pdf")
    with (
        WorkspaceScope.track_extra_folders([]),
        patch.object(_office_com, "convert", wraps=_office) as office,
    ):
        first = convert(deck.name, "pdf")
        hit = convert(deck.name, "pdf")
        assert hit.pop("reuse_note").startswith("unchanged since your check at ")
        assert hit == first and office.call_count == 1
        assert convert(deck.name, "pdf", "other.pdf")["path"] == "other.pdf"
        assert office.call_count == 2
        pdf.unlink()
        assert "reuse_note" not in convert(deck.name, "pdf")
        assert office.call_count == 3
        pdf.write_bytes(b"someone else's work")
        with pytest.raises(FileExistsError):
            convert(deck.name, "pdf")
        assert pdf.read_bytes() == b"someone else's work"
        slides = Presentation(deck)
        slides.core_properties.title = "Updated"
        slides.save(deck)
        with pytest.raises(FileExistsError):
            convert(deck.name, "pdf", "other.pdf")
        pdf.unlink()
        assert "reuse_note" not in convert(deck.name, "pdf")
        assert office.call_count == 4

"""A PDF downloaded without desktop Office keeps the shape of the slide and its contents."""

from pathlib import Path

import pypdfium2
import pytest
from PIL import ImageChops

from coscribe.tools.office.pptx.engine import build_deck

from .helpers import FakeToolCallingChatModel, _client_lg


@pytest.mark.parametrize(
    "width,height,viewport,page_width",
    [(960, 720, "", 720), (1280, 720, "", 960), (1536, 864, 'width="600" height="600"', 960)],
    ids=["4:3", "16:9", "16:9-with-square-svg-viewport"],
)
def test_pdf_download_keeps_slide_and_circle_proportions(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    width: int,
    height: int,
    viewport: str,
    page_width: int,
) -> None:
    workspace = tmp_path / "workspace"
    folder = workspace / "pages"
    folder.mkdir(parents=True)
    page = folder / "01.svg"
    center = height * 4 // 9
    page.write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" {viewport} viewBox="0 0 {width} {height}">'
        '<text id="title" x="40" y="70" font-size="32">Badge</text>'
        f'<circle cx="{center}" cy="{center}" r="{height // 9}" fill="#ff0000"/></svg>',
        encoding="utf-8",
    )
    deck = workspace / "badge.pptx"
    assert build_deck(folder, deck, resource_root=workspace).ok
    original = deck.read_bytes(), page.read_bytes()

    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        response = client.get(
            "/api/threads/t_review/slides/export", params={"path": deck.name, "format": "pdf"}
        )
    assert response.status_code == 200
    assert (deck.read_bytes(), page.read_bytes()) == original
    with pypdfium2.PdfDocument(response.content) as pdf:
        assert len(pdf) == 1
        slide = pdf[0]
        assert slide.get_size() == (page_width, 540)
        red, green, _ = slide.render(scale=1).to_pil().convert("RGB").split()
        bounds = ImageChops.subtract(red, green).point(lambda v: 255 if v > 127 else 0).getbbox()
        assert bounds == (180, 180, 300, 300)

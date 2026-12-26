"""Picture identity is independent of the editor's whole-deck concurrency guard."""

from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

import pytest
from lxml import etree
from PIL import Image
from pptx import Presentation
from pptx.chart.data import CategoryChartData

from ..test_deck_edit import _deck
from ..test_deck_engine import COVER
from ..test_deck_sections import SECTION
from ..test_deck_sections_objects import CHART
from .helpers import FakeToolCallingChatModel, _client_lg

_URL = "/api/threads/t_review/slides"
_PATH = {"path": "deck.pptx"}


def _fixture(tmp_path: Path) -> Path:
    root = tmp_path / "workspace"
    root.mkdir()
    return _deck(root, ("01.html", SECTION), ("02.svg", COVER), ("03.html", CHART))


def _revisions(client: Any) -> list[str | None]:
    response = client.get(_URL, params=_PATH)
    assert response.status_code == 200, response.text
    return [s["pictureRevision"] for s in response.json()["slides"]]


def _image(client: Any, index: int, revision: str | None) -> Any:
    return client.get(f"{_URL}/{index}/svg", params={**_PATH, "v": f"picture:{revision}"})


def test_read_and_external_image_change_do_not_redraw_other_pages(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    deck = _fixture(tmp_path)
    asset = deck.parent / "pages" / "assets" / "photo.png"
    old = asset.read_bytes()
    original_deck = deck.read_bytes()
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        initial = _revisions(client)
        assert all(initial) and _revisions(client) == initial
        pictures = [_image(client, i, rev) for i, rev in enumerate(initial)]
        assert all(
            p.status_code == 200 and p.headers["cache-control"] == "no-store" for p in pictures
        )
        Image.new("RGB", (96, 44), (201, 63, 23)).save(asset)
        changed = _revisions(client)
        assert changed[0] != initial[0] and changed[1:] == initial[1:]
        assert _image(client, 0, initial[0]).status_code == 409
        replaced = _image(client, 0, changed[0])
        assert replaced.status_code == 200 and replaced.content != pictures[0].content
        assert [_image(client, i, changed[i]).content for i in (1, 2)] == [
            p.content for p in pictures[1:]
        ]
        asset.write_bytes(old)
        assert _revisions(client) == initial
        assert _image(client, 0, changed[0]).status_code == 409
        assert _image(client, 0, initial[0]).content == pictures[0].content
        asset.unlink()
        assert _revisions(client)[0] is None
        assert _image(client, 0, initial[0]).status_code == 409
        assert client.get(f"{_URL}/0/svg", params=_PATH).status_code == 200
        assert deck.read_bytes() == original_deck


def test_real_save_changes_only_the_edited_picture_revision(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    deck = _fixture(tmp_path)
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        old = _revisions(client)
        pictures = [_image(client, i, rev).content for i, rev in enumerate(old)]
        parts = client.get(f"{_URL}/0/parts", params=_PATH).json()
        source = ET.fromstring(parts["source"])
        source.remove(next(child for child in source if child.get("id") == "band"))
        save = client.put(
            f"{_URL}/0/source",
            json={
                **_PATH,
                "source": ET.tostring(source, encoding="unicode"),
                "version": parts["version"],
                "removed_ids": ["band"],
            },
        )
        assert save.status_code == 200, save.text
        latest = _revisions(client)
        assert latest[0] != old[0] and latest[1:] == old[1:]
        assert all(_image(client, i, latest[i]).content == pictures[i] for i in (1, 2))
        assert _image(client, 0, latest[0]).content != pictures[0]
        assert "band" not in {s.name for s in Presentation(str(deck)).slides[0].shapes}
        stale = client.put(
            f"{_URL}/0/source",
            json={**_PATH, "source": parts["source"], "version": parts["version"]},
        )
        assert stale.status_code == 409


def test_native_chart_and_shared_default_styles_change_picture_revisions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    deck = _fixture(tmp_path)
    with _client_lg(tmp_path, monkeypatch, FakeToolCallingChatModel(responses=[])) as client:
        initial = _revisions(client)
        svg = _image(client, 2, initial[2]).content
        prs = Presentation(str(deck))
        chart = next(s.chart for s in prs.slides[2].shapes if s.has_chart)
        data = CategoryChartData()
        data.categories = ["first", "second"]
        data.add_series("Changed", [12, 78])
        chart.replace_data(data)
        prs.save(str(deck))
        edited = _revisions(client)
        assert edited[:2] == initial[:2] and edited[2] != initial[2]
        assert _image(client, 2, initial[2]).status_code == 409
        assert _image(client, 2, edited[2]).content != svg
        prs = Presentation(str(deck))
        defaults = prs.element.find(
            "{http://schemas.openxmlformats.org/presentationml/2006/main}defaultTextStyle"
        )
        assert defaults is not None
        # This native global input need not be rendered by the source-page SVG renderer.
        # All pages conservatively lose their identity when it changes.
        level = defaults.find("{http://schemas.openxmlformats.org/drawingml/2006/main}lvl1pPr")
        if level is None:
            level = etree.SubElement(
                defaults, "{http://schemas.openxmlformats.org/drawingml/2006/main}lvl1pPr"
            )
        level.set("marL", "900")
        prs.save(str(deck))
        changed = _revisions(client)
        assert all(a != b for a, b in zip(edited, changed, strict=True))
        assert all(_image(client, i, rev).status_code == 409 for i, rev in enumerate(edited))

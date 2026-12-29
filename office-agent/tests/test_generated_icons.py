"""One authored symbol is the only mutable object in a generated icon operation."""

import hashlib
import io
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import pytest
from coscribe_pptx import inspect_deck, inspect_page
from pptx import Presentation

from coscribe.tools.office.pptx import SlideChanged, slide_parts, step_history

from .test_deck_edit import _deck
from .test_deck_edit_safety import _snapshot
from .test_selection_tree import _CARD, _ICON

_ROW = (
    _CARD.replace('id="card"', 'id="row" transform="translate(12 8)"')
    .replace("深圳西涌", "03 低亮度")
    .replace('y="180"', 'y="150"')
    .replace(
        "</svg>",
        """
    <image href="assets/photo.png" x="604" y="130" width="96" height="44"/>
    <image href="assets/photo.png" x="724" y="130" width="96" height="44"/>
    </svg>""",
    )
    .format(
        '<path id="mark" d="M10 15 L54 19 L14 30 Z" fill="#121832"/>'
        '<g id="nested" transform="scale(2)">'
        + _ICON.replace('x="64" y="120"', 'id="building" x="32" y="60"')
        + "</g>"
    )
)


def _neighbours(svg: str) -> list:
    return [
        (node.tag, node.attrib, (node.text or "").strip())
        for node in ET.fromstring(svg).iter()
        if not node.get("data-icon") and node.get("id") != "nested"
    ]


def _export_neighbours(data: bytes) -> list:
    slide = Presentation(io.BytesIO(data)).slides[0]
    group, *pictures = slide.shapes
    # Compiler-generated numeric IDs may change when the icon's strokes disappear.
    return [
        (shape.left, shape.top, shape.width, shape.height, getattr(shape, "text", None))
        for shape in [*group.shapes, *pictures]
        if shape.name in {"panel", "title", "mark"} or shape in pictures
    ]


def _relations(data: bytes) -> dict[str, bytes]:
    with ZipFile(io.BytesIO(data)) as archive:
        return {
            name: archive.read(name)
            for name in archive.namelist()
            if name.endswith(".rels") or name.startswith("ppt/media/")
        }


def _read(deck):
    parts = slide_parts(deck, 0, deck.parent, bind_objects=True, include_selection=True)
    view = parts["selection"]
    node = next(n for n in view["tree"] if n["kind"] == "icon")
    return parts, node


def _apply(deck, parts, node, action, **values):
    from coscribe.tools.office.pptx import save_slide

    return save_slide(
        deck,
        0,
        resource_root=deck.parent,
        version=parts["version"],
        icon={
            "revision": parts["selection"]["revision"],
            "key": node["key"],
            "action": action,
            **values,
        },
    )


@pytest.mark.parametrize("source", [_CARD.format(_ICON), _ROW], ids=["city", "row"])
@pytest.mark.parametrize("action", ["move", "tint", "delete"])
def test_symbol_round_trip(tmp_path: Path, source: str, action: str) -> None:
    deck = _deck(tmp_path, ("01.svg", source))
    page = tmp_path / "pages/01.svg"
    before, original = deck.read_bytes(), page.read_bytes()
    parts, node = _read(deck)
    projection = inspect_page(
        source, slide_key=parts["slide_id"], svg_dir=page.parent, resource_root=tmp_path
    )
    assert node["parent"] in {n.key for n in projection.tree if n.kind == "group"}
    assert tuple(node["actions"]) == next(n.actions for n in projection.tree if n.kind == "icon")
    assert set(node["actions"]) == {"move", "tint", "delete"}
    args = {"move": {"x": 85, "y": 45}, "tint": {"color": "#12AB34"}, "delete": {}}
    result = _apply(deck, parts, node, action, **args[action])
    assert result["version"] != parts["version"]
    changed = page.read_text(encoding="utf-8")
    assert _neighbours(changed) == _neighbours(source)
    exported = deck.read_bytes()
    assert _relations(exported) == _relations(before)
    assert _export_neighbours(exported) == _export_neighbours(before)
    assert len(_export_neighbours(exported)) == (5 if source == _ROW else 2)
    detached = inspect_deck(exported, include_tree=True)
    assert all(n.key != node["key"] for n in detached.slides[0].tree)
    current = slide_parts(deck, 0, tmp_path, bind_objects=True, include_selection=True)
    tree = current["selection"]["tree"]
    icons = [n for n in tree if n["kind"] == "icon"]
    if action == "delete":
        assert not icons and result["key"] is None
    else:
        [after] = icons
        assert after["key"] == result["key"] and after["paint_path"] == node["paint_path"]
        if action == "move":
            assert after["world_box"][:2] == ((182, 98) if source == _ROW else (85, 45))
        else:
            assert after["world_box"] == node["world_box"] and "#12AB34" in changed
    saved = _snapshot(tmp_path)
    with pytest.raises(SlideChanged):
        _apply(deck, parts, node, "delete")
    assert _snapshot(tmp_path) == saved
    # Even an undo performed in a different ZIP time slot restores the original file.
    with patch("zipfile.time.localtime", return_value=(2023, 5, 6, 12, 0, 0, 5, 126, 0)):
        step_history(deck, -1, resource_root=tmp_path)
    assert page.read_bytes() == original and deck.read_bytes() == before


@pytest.mark.parametrize(
    ("attr", "reason"),
    [
        ('data-locked="true"', "locked"),
        ('data-owner="master"', "inherited"),
        ('opacity="0.5"', "unsupported_group"),
    ],
)
def test_protected_group_keeps_files_and_history(tmp_path: Path, attr: str, reason: str) -> None:
    from coscribe.tools.office.pptx import SectionError

    source = _CARD.format(_ICON).replace('<g id="card"', f'<g id="card" {attr}')
    deck = _deck(tmp_path, ("01.svg", source))
    before = _snapshot(tmp_path)
    parts, node = _read(deck)
    assert not node["actions"] and node["refusal"] == reason
    with pytest.raises(SectionError):
        _apply(deck, parts, node, "delete")
    assert _snapshot(tmp_path) == before


def test_ambiguous_source_never_writes_by_index(tmp_path: Path) -> None:
    from coscribe.tools.office.pptx import SectionError, save_slide

    source = _CARD.format(_ICON + _ICON)
    deck = _deck(tmp_path, ("01.svg", source))
    before = _snapshot(tmp_path)
    parts = slide_parts(deck, 0, tmp_path, bind_objects=True, include_selection=True)
    assert "selection" not in parts
    with pytest.raises(SectionError, match="ambiguous"):
        save_slide(
            deck,
            0,
            resource_root=tmp_path,
            version=parts["version"],
            icon={
                "revision": hashlib.sha256(source.encode()).hexdigest(),
                "key": "svg:card",
                "action": "delete",
            },
        )
    assert _snapshot(tmp_path) == before


def test_refused_target_and_failed_export_leave_history_intact(tmp_path: Path, monkeypatch) -> None:
    from coscribe.tools.office.pptx import SectionError
    from coscribe.tools.office.pptx.engine import view_edit

    deck = _deck(tmp_path, ("01.svg", _CARD.format(_ICON)))
    parts, node = _read(deck)
    before = _snapshot(tmp_path)
    with pytest.raises(SlideChanged):
        _apply(deck, {**parts, "selection": {"revision": "0" * 64}}, node, "delete")
    with pytest.raises(SectionError):
        _apply(deck, parts, {"key": "svg:panel"}, "delete")
    with pytest.raises(SectionError):
        _apply(deck, parts, node, "tint", color="invalid")

    def fail(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(view_edit, "build_deck", fail)
    with pytest.raises(OSError, match="disk full"):
        _apply(deck, parts, node, "move", x=12, y=78)
    assert _snapshot(tmp_path) == before


def test_undo_restores_the_original_chart_workbook_bytes(tmp_path: Path) -> None:
    from coscribe_pptx.manifest import MANIFEST, archive_digest, package_digest, read_manifest

    from .test_deck_sections_objects import CHART

    deck = _deck(tmp_path, ("01.svg", _CARD.format(_ICON)), ("02.html", CHART))
    original = deck.read_bytes()
    with ZipFile(deck) as archive:
        assert any(n.endswith(".xlsx") for n in archive.namelist())
    parts, node = _read(deck)
    _apply(deck, parts, node, "tint", color="#FFEEDD")
    from contextlib import ExitStack
    from datetime import datetime
    from importlib.util import find_spec

    with ExitStack() as clock:
        clock.enter_context(
            patch("zipfile.time.localtime", return_value=(2023, 5, 6, 12, 0, 0, 5, 126, 0))
        )
        if find_spec("xlsxwriter"):
            # XlsxWriter fixes ZIP times but stamps the inner core properties separately.
            class Later(datetime):
                @classmethod
                def now(cls, tz=None):
                    return cls(2023, 5, 6, tzinfo=tz)

            clock.enter_context(patch("xlsxwriter.core.datetime", Later))
        step_history(deck, -1, resource_root=tmp_path)
    assert deck.read_bytes() == original
    manifest = read_manifest(tmp_path / "pages" / MANIFEST)
    assert manifest["package"] == package_digest(deck)
    assert manifest["archive"] == archive_digest(deck, manifest["package"])


@pytest.mark.parametrize(
    ("action", "values", "fault"),
    [("move", {"x": 85, "y": 45}, "label"), ("tint", {"color": "#12AB34"}, "picture")],
)
def test_icon_edit_rejects_an_unrelated_change_before_capture(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, action: str, values: dict, fault: str
) -> None:
    from PIL import Image
    from pptx.opc.constants import RELATIONSHIP_TYPE as RT

    from coscribe.tools.office.pptx.engine.panel_check import PanelCheck
    from coscribe.tools.office.pptx.engine.panel_revision import UnexpectedChange

    deck = _deck(tmp_path, ("01.svg", _ROW))
    parts, node = _read(deck)
    before = _snapshot(tmp_path)
    original = deck.read_bytes()
    capture = PanelCheck.capture

    def corrupt(check, prs):
        slide = prs.slides[0]
        if fault == "label":
            [label] = slide.element.xpath(".//a:t")
            assert label.text == "03 低亮度"
            label.text = "Wrong label"
        else:
            [rel] = [r for r in slide.part.rels.values() if r.reltype == RT.IMAGE]
            image = io.BytesIO()
            Image.new("RGB", (96, 44), "red").save(image, "PNG")
            rel.target_part._blob = image.getvalue()
        capture(check, prs)

    with monkeypatch.context() as patcher:
        patcher.setattr(PanelCheck, "capture", corrupt)
        with pytest.raises(UnexpectedChange):
            _apply(deck, parts, node, action, **values)
    assert _snapshot(tmp_path) == before

    saved = _apply(deck, parts, node, action, **values)
    assert saved["receipt"]["requested"] == [f"{action} slide 1 icon {node['key']}"]
    assert saved["receipt"]["collateral"] == []
    assert _export_neighbours(deck.read_bytes()) == _export_neighbours(original)
    assert _relations(deck.read_bytes()) == _relations(original)


@pytest.mark.parametrize("named", [True, False])
def test_title_then_grouped_icon_keeps_source_and_history(tmp_path: Path, named: bool) -> None:
    from coscribe.tools.office.pptx import save_slide

    source = _CARD.format(
        _ICON.replace("<use", '<use id="left"')
        + _ICON.replace("<use", '<use id="right"').replace('x="64"', 'x="164"')
    )
    if not named:
        source = source.replace(' id="title"', "")
    deck = _deck(tmp_path, ("01.svg", source))
    before = deck.read_bytes()
    parts, left = _read(deck)
    result = save_slide(
        deck,
        0,
        source=parts["source"].replace("深圳西涌", "深圳 &amp; 西冲"),
        version=parts["version"],
        resource_root=tmp_path,
        removed_ids=[],
    )
    assert result["name"] == "01.svg"
    assert not result["receipt"]["collateral"]
    edited = deck.read_bytes()
    assert edited != before
    current, _ = _read(deck)
    assert "深圳 &amp; 西冲" in current["source"]
    assert [p["object_id"] for p in current["parts"]] == [p["object_id"] for p in parts["parts"]]
    saved = _snapshot(tmp_path)
    with pytest.raises(SlideChanged):
        _apply(deck, parts, left, "delete")
    assert _snapshot(tmp_path) == saved
    right = next(n for n in current["selection"]["tree"] if n["key"] == "svg:right")
    _apply(deck, current, right, "delete")
    final, remaining = _read(deck)
    assert remaining["key"] == "svg:left"
    assert "深圳 &amp; 西冲" in final["source"]
    assert not any(n["key"] == "svg:right" for n in final["selection"]["tree"])
    step_history(deck, -1, resource_root=tmp_path)
    assert deck.read_bytes() == edited
    step_history(deck, -1, resource_root=tmp_path)
    assert deck.read_bytes() == before


def test_text_save_refuses_unrelated_rebuild_change(tmp_path: Path, monkeypatch) -> None:
    from coscribe.tools.office.pptx import save_slide
    from coscribe.tools.office.pptx.engine import local_edit
    from coscribe.tools.office.pptx.engine.panel_check import PanelCheck
    from coscribe.tools.office.pptx.engine.panel_revision import UnexpectedChange

    deck = _deck(tmp_path, ("01.svg", _ROW))
    parts, _ = _read(deck)
    before = _snapshot(tmp_path)
    capture = PanelCheck.capture

    def force_rebuild(*args, removed=None):
        assert removed is None
        return None

    monkeypatch.setattr(local_edit, "plan", force_rebuild)

    def corrupt(check, prs):
        [label] = prs.slides[0].element.xpath(".//a:t")
        assert label.text == "03 低照度"
        prs.slides[0].shapes[0].shapes[0].left += 100000
        capture(check, prs)

    monkeypatch.setattr(PanelCheck, "capture", corrupt)
    with pytest.raises(UnexpectedChange):
        save_slide(
            deck,
            0,
            source=parts["source"].replace("03 低亮度", "03 低照度"),
            version=parts["version"],
            resource_root=tmp_path,
            removed_ids=[],
        )
    assert _snapshot(tmp_path) == before


def test_mixed_edit_does_not_discard_a_style_change(tmp_path: Path) -> None:
    from coscribe.tools.office.pptx import save_slide

    deck = _deck(tmp_path, ("01.svg", _CARD.format(_ICON)))
    parts, _ = _read(deck)
    source = parts["source"].replace("深圳西涌", "深圳西冲")
    source = source.replace("color:#FFFFFF", "color:#112233")
    assert "color:#112233" in source
    save_slide(
        deck, 0, source=source, version=parts["version"], resource_root=tmp_path, removed_ids=[]
    )
    saved = slide_parts(deck, 0, tmp_path)
    assert "深圳西冲" in saved["source"]
    assert "color:#112233" in saved["source"]

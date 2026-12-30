"""#1359: one middle-slide text edit, with both neighbours checked independently."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

import pytest
from PIL import Image
from pptx import Presentation
from pptx.opc.constants import CONTENT_TYPE as CT
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.opc.package import Part
from pptx.opc.packuri import PackURI
from pptx.util import Emu

from coscribe.tools.office.pptx import (
    DeckChangedError,
    ImportedSlides,
    PresentationToolkit,
    SectionError,
    add_comment,
    delete_slide,
    insert_slide,
    read_comments,
    save_slide,
    slide_parts,
)
from coscribe.tools.office.pptx.engine import build_deck
from coscribe.tools.office.pptx.engine.native_edit import capabilities

_P = "http://schemas.openxmlformats.org/presentationml/2006/main"
_LABELS = ("First", "Before", "Last")


def _comment(prs: Any) -> None:
    # A native PowerPoint comment and its author, separate from card comments.
    package = prs.part.package
    authors = (
        f'<p:cmAuthorLst xmlns:p="{_P}"><p:cmAuthor id="0" name="Peer" '
        'initials="P" lastIdx="1" clrIdx="0"/></p:cmAuthorLst>'
    )
    comment = (
        f'<p:cmLst xmlns:p="{_P}"><p:cm authorId="0" idx="1">'
        '<p:pos x="10" y="10"/><p:text>Leave intact</p:text></p:cm></p:cmLst>'
    )
    prs.part.relate_to(
        Part(PackURI("/ppt/commentAuthors.xml"), CT.PML_COMMENT_AUTHORS, package, authors.encode()),
        RT.COMMENT_AUTHORS,
    )
    prs.slides[2].part.relate_to(
        Part(PackURI("/ppt/comments/comment1.xml"), CT.PML_COMMENTS, package, comment.encode()),
        RT.COMMENTS,
    )


def _fixture(root: Path, kind: str, width: int, height: int) -> Path:
    deck = root / "deck.pptx"
    folder = root / "pages"
    folder.mkdir()
    image = folder / "logo.png"
    Image.new("RGB", (60, 40), "#0088bb").save(image)
    prs = Presentation()
    prs.slide_width, prs.slide_height = Emu(width * 9525), Emu(height * 9525)
    template = None
    if kind in ("uploaded", "template"):
        for label in _LABELS:
            slide = prs.slides.add_slide(prs.slide_layouts[6])
            if kind == "uploaded":
                slide.shapes.add_textbox(200000, 200000, 3000000, 500000).text = label
                slide.notes_slide.notes_text_frame.text = f"Notes for {label}"
                slide.shapes.add_picture(str(image), 900000, 1000000)
            else:
                slide.shapes.add_shape(1, 240000, 3300000, 3000000, 200000).name = "Brand"
        if kind == "uploaded":
            _comment(prs)
            prs.slides[0].shapes.add_table(2, 2, 200000, 2000000, 4000000, 1000000).table.cell(
                0, 0
            ).text = "Q4"
            prs.save(str(deck))
            return deck
        template = root / "template.pptx"
        prs.save(str(template))
    for index, label in enumerate(_LABELS, 1):
        if kind == "mixed" and index == 2:
            (folder / "02.html").write_text(
                '<section><h1 style="left:72px;top:80px;width:600px;height:120px">Before</h1>'
                "</section>",
                encoding="utf-8",
            )
            continue
        attr = f'data-template-slide="{index}"' if template else ""
        svg = (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" {attr}>'
            f'<desc id="notes">Notes for {label}</desc>'
            f'<text id="title" x="60" y="90" font-size="32">{label}</text>'
            '<rect id="band" x="50" y="160" width="330" height="30" fill="#236576"/>'
            '<image href="logo.png" x="130" y="240" width="90" height="60"/></svg>'
        )
        (folder / f"{index:02}.svg").write_text(svg, encoding="utf-8")
    built = build_deck(folder, deck, resource_root=root, template=template)
    assert built.ok, [p.errors for p in built.pages]
    add_comment(
        deck, slide="03", x=0.25, y=0.5, element="title", text="Keep", author="Peer", sent=False
    )
    if kind == "external":
        # Keep the original source folder. A peer edited a different slide in PowerPoint.
        prs = Presentation(str(deck))
        prs.slides[0].shapes.add_table(2, 2, 200000, 2200000, 4000000, 800000).table.cell(
            0, 0
        ).text = "Peer"
        _comment(prs)
        prs.save(str(deck))
    return deck


def _inventory(deck: Path, kind: str) -> dict[str, Any]:
    """Walk each slide's OPC relationships, including notes back edges and shared media."""
    prs = Presentation(str(deck))
    assert len(prs.slides) == 3
    inventory: dict[str, Any] = {
        "size": (prs.slide_width, prs.slide_height),
        "ids": [s.slide_id for s in prs.slides],
        "comments": read_comments(deck) if kind != "uploaded" else [],
    }

    def visit(part: Any) -> None:
        name = str(part.partname)
        if name in inventory:
            return
        # Complete part contents cover geometry, text, styling and opaque native objects.
        inventory[name] = (
            part.content_type,
            hashlib.sha256(part.blob).hexdigest(),
            sorted((r.rId, r.reltype, r.target_ref, r.is_external) for r in part.rels.values()),
        )
        for rel in part.rels.values():
            if not rel.is_external:
                visit(rel.target_part)

    for index in (0, 2):
        slide = prs.slides[index]
        assert slide.has_notes_slide and _LABELS[index] in slide.notes_slide.notes_text_frame.text
        assert any(r.reltype == RT.IMAGE for r in slide.part.rels.values())
        assert len(slide.shapes) >= 2
        inventory[f"slide{index}"] = str(slide.part.partname)
        visit(slide.part)
    if kind != "uploaded":
        assert inventory["comments"][0]["text"] == "Keep"
    if kind in ("external", "uploaded"):
        visit(prs.part.part_related_by(RT.COMMENT_AUTHORS))
        assert "/ppt/comments/comment1.xml" in inventory
    return inventory


def _card(deck: Path, kind: str) -> None:
    if kind == "uploaded":
        prs = Presentation(str(deck))
        model = capabilities(deck, "thread", prs, deck.read_bytes())
        assert model
        slide = model["slides"][1]
        ImportedSlides.edit(
            deck,
            "thread",
            model["version"],
            slide["id"],
            prs.slides[1].shapes[0].shape_id,
            "text",
            "After",
        )
        return
    page = slide_parts(deck, 1, deck.parent)
    save_slide(
        deck,
        1,
        source=page["source"].replace("Before", "After"),
        version=page["version"],
        resource_root=deck.parent,
    )


@pytest.mark.parametrize("route", ["agent", "card"])
@pytest.mark.parametrize("kind", ["svg", "mixed", "template", "uploaded", "external"])
@pytest.mark.parametrize(
    "width,height", [(960, 720), (1280, 720), (1600, 900)], ids=["960x720", "1280x720", "1600x900"]
)
def test_middle_slide_edit(tmp_path: Path, kind: str, route: str, width: int, height: int) -> None:
    deck = _fixture(tmp_path, kind, width, height)
    before = _inventory(deck, kind)
    assert before["size"] == (width * 9525, height * 9525)
    if route == "agent":
        PresentationToolkit(tmp_path).edit_pptx_text(deck.name, 2, find="Before", replace="After")
    else:
        original = deck.read_bytes()
        try:
            _card(deck, kind)
        except (SectionError, DeckChangedError) as exc:
            # Only the recorded refusals count as known gaps. A different
            # exception, a changed file or a lost sidecar comment still fails CI.
            assert deck.read_bytes() == original
            assert _inventory(deck, kind) == before
            if kind == "external":
                assert isinstance(exc, DeckChangedError)
            else:
                raise
            pytest.xfail(f"#1359 {kind} card {width}x{height}: {exc}")
    assert _inventory(deck, kind) == before
    slide = Presentation(str(deck)).slides[1]
    assert any(s.has_text_frame and s.text == "After" for s in slide.shapes)


@pytest.mark.parametrize("width,height", [(960, 720), (1280, 720), (1600, 900)])
@pytest.mark.parametrize("kind", ["svg", "template"])
def test_layout_ink_uses_the_effective_background(
    tmp_path: Path, width: int, height: int, kind: str
) -> None:
    from pptx.dml.color import RGBColor

    from coscribe.tools.office.pptx.engine.view_template import effective_background

    prs = Presentation(str(_fixture(tmp_path, kind, width, height)))
    slide = prs.slides[1]
    layout = slide.slide_layout
    for owner, rgb in (
        (layout.slide_master, "132B42"),
        (layout, "26354A"),
        (slide, "FAFAFA"),
    ):
        fill = owner.background.fill
        fill.solid()
        fill.fore_color.rgb = RGBColor.from_string(rgb)
        assert effective_background(slide) == "#" + rgb


@pytest.mark.parametrize("width,height", [(960, 720), (1600, 900)])
def test_last_svg_keeps_size_and_refuses_a_resize(tmp_path: Path, width: int, height: int) -> None:
    deck = _fixture(tmp_path, "svg", width, height)
    for index in range(3):
        page = slide_parts(deck, index, tmp_path)
        save_slide(
            deck, index, source=page["source"], version=page["version"], resource_root=tmp_path
        )
    prs = Presentation(str(deck))
    assert (prs.slide_width, prs.slide_height) == (width * 9525, height * 9525)
    band = next(s for s in prs.slides[0].shapes if s.name == "band")
    assert (band.left, band.width) == (50 * 9525, 330 * 9525)
    page = slide_parts(deck, 0, tmp_path)
    before = deck.read_bytes()
    with pytest.raises(SectionError, match="cannot change the deck size"):
        save_slide(
            deck,
            0,
            source=page["source"].replace(f' data-page-size="{width}x{height}"', ""),
            version=page["version"],
            resource_root=tmp_path,
        )
    assert deck.read_bytes() == before


@pytest.mark.parametrize("width,height", [(960, 720), (1600, 900)])
def test_deleting_last_size_source_keeps_inherited_canvas(
    tmp_path: Path, width: int, height: int
) -> None:
    deck = _fixture(tmp_path, "mixed", width, height)
    insert_slide(deck, 2, "<section/>", resource_root=tmp_path)
    if width == 1600:
        page = slide_parts(deck, 0, tmp_path)
        save_slide(deck, 0, source=page["source"], version=page["version"], resource_root=tmp_path)
    # Remove the two originals carrying a size, then the old unmarked section.
    for index in (2, 0, 0):
        delete_slide(deck, index, resource_root=tmp_path)
        prs = Presentation(str(deck))
        assert (prs.slide_width, prs.slide_height) == (width * 9525, height * 9525)


@pytest.mark.parametrize("width,height", [(960, 720), (1600, 900), (1920, 1080)])
def test_template_card_preserves_physical_canvas(tmp_path: Path, width: int, height: int) -> None:
    from base64 import b64decode

    deck = _fixture(tmp_path, "template", width, height)
    page = slide_parts(deck, 1, tmp_path, bind_objects=True)
    layer = b64decode(page["underlay"].split(",")[1]).decode()
    assert f'viewBox="0 0 {width * 3 // 2} {height * 3 // 2}"' in layer
    save_slide(
        deck,
        1,
        source=page["source"].replace("Before", "After"),
        version=page["version"],
        resource_root=tmp_path,
        removed_ids=[],
    )
    prs = Presentation(deck)
    assert (prs.slide_width, prs.slide_height) == (width * 9525, height * 9525)
    band = next(s for s in prs.slides[1].shapes if s.name == "band")
    assert (band.left, band.top, band.width, band.height) == tuple(
        v * 9525 for v in (50, 160, 330, 30)
    )

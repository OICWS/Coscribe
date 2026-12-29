"""The engine reports authored objects even when conversion coalesces their drawing."""

import io

import pytest
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE

from coscribe.tools.office.pptx.engine import convert_page

_CARD = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 720">
  <g id="card">
    <rect id="panel" x="30" y="30" width="500" height="250" fill="#121832"/>
    {}
    <text id="title" x="50" y="180" font-size="26" fill="#ffffff">深圳西涌</text>
  </g>
</svg>"""
_ICON = '<use data-icon="building" x="64" y="120" width="40" height="40" stroke="#C2410C"/>'


@pytest.mark.parametrize(
    ("middle", "kind", "parts"),
    [
        (_ICON, "icon", (0, 0, 1)),
        ('<path d="M64 120 L104 160 L64 160 Z" fill="#ffffff"/>', "drawing", (0, 0, 1)),
        ('<circle cx="84" cy="140" r="20" fill="#ffffff"/>', "shape", (0, 1, 2)),
    ],
)
def test_group_and_children_keep_their_actual_section_members(middle, kind, parts):
    from coscribe_pptx import convert_page as shared
    from coscribe_pptx import inspect_page

    assert shared is convert_page
    source = _CARD.format(middle)
    page = inspect_page(source, slide_key="city")
    assert page == inspect_page(source, slide_key="city")
    assert page.section == convert_page(source)[0]
    group, panel, child, title = page.tree
    assert [n.kind for n in page.tree] == ["group", "shape", kind, "text"]
    assert len({n.key for n in page.tree}) == 4
    assert all(n.parent == group.key for n in (panel, child, title))
    assert [n.members for n in (panel, child, title)] == [(i,) for i in parts]
    assert group.members == tuple(sorted(set(parts)))
    assert child.paint_path == (0, 1)
    if kind == "icon":
        assert child.world_box == (64, 120, 40, 40)
        assert group.world_box == (30, 30, 500, 250)


def test_ambiguous_source_and_reordered_paint_refuse_projection():
    from coscribe_pptx import inspect_page

    for source in (
        _CARD.format(_ICON.replace("<use", '<use id="panel"')),
        _CARD.format(_ICON + _ICON),
        _CARD.format(_ICON).replace("</text>", "</text>" + _ICON.replace("64", "400")),
    ):
        with pytest.raises(ValueError):
            inspect_page(source, slide_key="city")


def test_a_text_between_two_icons_that_touch_it_stays_in_the_drawing():
    from coscribe_pptx import inspect_page

    source = _CARD.format(_ICON).replace("</text>", "</text>" + _ICON.replace("64", "90"))
    page = inspect_page(source, slide_key="city")
    assert [n.members for n in page.tree] == [(0,)] * len(page.tree)


def test_native_group_projection_keeps_the_existing_top_level_contract():
    from coscribe_pptx import inspect_deck

    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    group = slide.shapes.add_group_shape()
    for box in [(30, 30, 500, 250), (64, 120, 40, 40)]:
        group.shapes.add_shape(MSO_SHAPE.RECTANGLE, *(v * 9525 for v in box))
    group.left += 95250
    out = io.BytesIO()
    prs.save(out)
    data = out.getvalue()
    snapshot = inspect_deck(data, include_tree=True)
    assert snapshot == inspect_deck(data, include_tree=True)
    page = snapshot.slides[0]
    assert page.objects == inspect_deck(data).slides[0].objects
    parent, panel, symbol = page.tree
    assert panel.parent == symbol.parent == parent.key
    assert symbol.local_box == (609600, 1143000, 381000, 381000)
    assert symbol.world_box == (704850, 1143000, 381000, 381000)
    assert parent.transform == (1, 0, 0, 1, 95250, 0)
    assert parent.actions == ("move", "resize")
    assert all(not n.actions and n.refusal for n in (panel, symbol))
    group.shapes[1]._element.xpath(".//p:cNvPr")[0].set("id", "3")
    out = io.BytesIO()
    prs.save(out)
    with pytest.raises(ValueError, match="ambiguous"):
        inspect_deck(out.getvalue(), include_tree=True)


def test_nested_symbol_has_local_and_world_geometry_and_counts_the_defs_holder():
    from coscribe_pptx import inspect_page

    source = _CARD.format(f'<g transform="scale(2)">{_ICON}</g>').replace(
        '<g id="card">', '<defs/><g id="card" transform="translate(10 5)">'
    )
    page = inspect_page(source, slide_key="city")
    symbol = next(n for n in page.tree if n.kind == "icon")
    assert symbol.paint_path == (0, 1, 0)
    assert symbol.local_box == (64, 120, 40, 40)
    assert symbol.world_box == (138, 245, 80, 80)
    assert symbol.members == (1,)


def test_generated_text_inherits_ancestor_styles_without_double_translation():
    from coscribe_pptx import inspect_page

    def page(body):
        return inspect_page(
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 720">{body}</svg>',
            slide_key="title",
        )

    direct = page('<text x="300" y="100" font-size="48" text-anchor="end">Title</text>')
    grouped = page(
        '<g font-size="48" transform="translate(20 30)"><g text-anchor="end">'
        '<text x="300" y="100">Title</text></g></g>'
    )
    x, y, w, h = direct.tree[0].local_box
    assert grouped.tree[-1].local_box == (x, y, w, h)
    assert grouped.tree[-1].world_box == pytest.approx((x + 20, y + 30, w, h))


def test_native_placeholder_uses_layout_geometry_without_materializing_it():
    from coscribe_pptx import inspect_deck

    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[5])
    title = slide.shapes.title
    title.text = "Quarterly results"
    assert title._element.spPr.xfrm is None
    expected = (title.left, title.top, title.width, title.height)
    out = io.BytesIO()
    prs.save(out)
    before = slide._element.xml
    deck = inspect_deck(out.getvalue(), presentation=prs, include_tree=True)
    node = deck.slides[0].tree[0]
    assert node.local_box == node.world_box == expected
    assert slide._element.xml == before

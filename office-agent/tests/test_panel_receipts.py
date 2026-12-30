"""A Slides panel receipt describes only the operation that the user submitted."""

from pathlib import Path

import pytest
from pptx import Presentation

from coscribe.tools.office.pptx import (
    SectionError,
    move_slide,
    save_slide,
    slide_parts,
    step_history,
)

from .test_deck_edit import _deck
from .test_deck_edit_safety import _snapshot
from .test_deck_view_template import _build, _page, _template
from .tools.office.pptx.test_verified_edits import _change_member


def deck_pair(root: Path, template: bool = False) -> Path:
    other = _page('data-template-slide="2"' if template else "").replace("第三季度汇报", "Other")
    if template:
        _template(root / "t.pptx")
        return _build(root, _page('data-template-slide="1"'), other)
    return _deck(root, ("01.svg", _page()), ("02.svg", other))


def _save(deck: Path) -> dict:
    slide = slide_parts(deck, 0, deck.parent, bind_objects=True)
    return save_slide(
        deck,
        0,
        source=slide["source"].replace("第三季度汇报", "Edited"),
        version=slide["version"],
        resource_root=deck.parent,
        removed_ids=[],
    )


@pytest.mark.parametrize("template", [False, True])
def test_panel_text_receipt_and_reversible_history(tmp_path: Path, template: bool) -> None:
    deck = deck_pair(tmp_path, template)
    receipt = _save(deck)["receipt"]
    assert "text slide 1 object title" in receipt["requested"]
    assert receipt["collateral"] == []
    assert all("slide 2" not in field for field in receipt["requested"])
    for step, title in [(-1, "第三季度汇报"), (1, "Edited")]:
        result = step_history(deck, step, resource_root=tmp_path)
        assert "slide 1" in " ".join(result["receipt"]["requested"])
        assert result["receipt"]["collateral"] == []
        assert Presentation(deck).slides[0].shapes[-1].text == title


@pytest.mark.parametrize("template", [False, True])
@pytest.mark.parametrize("action", ["edit", "undo", "redo"])
def test_panel_protects_other_pages(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, template: bool, action: str
) -> None:
    deck = deck_pair(tmp_path, template)
    if action != "edit":
        _save(deck)
    if action == "redo":
        step_history(deck, -1, resource_root=tmp_path)
    before = _snapshot(tmp_path)
    _change_member(monkeypatch, "ppt/slides/slide2.xml", b"Other", b"Lost")
    with pytest.raises(SectionError, match="collateral"):
        if action == "edit":
            _save(deck)
        else:
            step_history(deck, -1 if action == "undo" else 1, resource_root=tmp_path)
    assert _snapshot(tmp_path) == before


def test_reorder_keeps_the_contents_with_the_page(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    deck = deck_pair(tmp_path)
    receipt: dict[str, list[str]] = {}
    move_slide(deck, 0, 1, resource_root=tmp_path, receipt=receipt)
    assert "move slide 1 to 2" in receipt["requested"]
    assert [s.shapes[-1].text for s in Presentation(deck).slides] == ["Other", "第三季度汇报"]
    assert "slide order" in step_history(deck, -1, resource_root=tmp_path)["receipt"]["requested"]
    assert "slide order" in step_history(deck, 1, resource_root=tmp_path)["receipt"]["requested"]
    before = _snapshot(tmp_path)
    _change_member(monkeypatch, "ppt/slides/slide2.xml", b"Other", b"Lost")
    with pytest.raises(SectionError, match="collateral"):
        move_slide(deck, 0, 1, resource_root=tmp_path)
    assert _snapshot(tmp_path) == before


def test_another_object_on_the_edited_page_is_not_in_scope(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    subtitle = '<text id="subtitle" x="64" y="300" font-size="24">Keep this text</text>'
    deck = _deck(tmp_path, ("01.svg", _page(body=subtitle)))
    before = _snapshot(tmp_path)
    _change_member(monkeypatch, "ppt/slides/slide1.xml", b"Keep this text", b"Wrong object")
    with pytest.raises(SectionError, match="collateral"):
        _save(deck)
    assert _snapshot(tmp_path) == before


def test_inserting_text_keeps_renumbered_template_artwork(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from copy import deepcopy

    from coscribe_pptx import sections
    from lxml import etree
    from pptx.enum.shapes import MSO_CONNECTOR

    path = tmp_path / "t.pptx"
    _template(path)
    prs = Presentation(path)
    shapes = prs.slides[0].shapes
    connector = shapes.add_connector(MSO_CONNECTOR.STRAIGHT, 0, 0, 1, 1)
    connector.begin_connect(shapes[-3], 0)
    prs.save(path)
    deck = _build(tmp_path, _page('data-template-slide="1"'))

    def insert(key: str) -> dict:
        slide = slide_parts(deck, 0, tmp_path, bind_objects=True)
        root = etree.fromstring(slide["source"].encode())
        extra = deepcopy(root[0])
        extra.set("id", key)
        root.append(extra)
        return save_slide(
            deck,
            0,
            source=etree.tostring(root, encoding="unicode"),
            version=slide["version"],
            resource_root=tmp_path,
            removed_ids=[],
        )

    before_id = Presentation(deck).slides[0].shapes[0].shape_id
    key = "new-" + "a" * 32
    assert f"insert slide 1 object {key}" in insert(key)["receipt"]["requested"]
    saved = Presentation(deck).slides[0].shapes
    assert saved[0].shape_id != before_id
    [start] = saved[2].element.xpath(".//a:stCxn")
    assert start.get("id") == str(saved[0].shape_id)

    original = sections.renumber

    def miswire(slide, copied):
        original(slide, copied)
        [start] = slide.shapes[2].element.xpath(".//a:stCxn")
        start.set("id", str(slide.shapes[1].shape_id))

    monkeypatch.setattr(sections, "renumber", miswire)
    before = _snapshot(tmp_path)
    with pytest.raises(SectionError, match="template artwork"):
        insert("new-" + "b" * 32)
    assert _snapshot(tmp_path) == before


def damage_dependency(slide, fault: str) -> None:
    from io import BytesIO
    from zipfile import ZipFile

    chart = next(shape.chart_part for shape in slide.shapes if shape.has_chart)
    if fault == "notes":
        slide.notes_slide.notes_text_frame.text = "Lost"
    elif fault == "chart":
        assert b">5410<" in chart.blob
        chart.blob = chart.blob.replace(b">5410<", b">9000<")
    else:
        [link] = chart.rels.values()
        book = link.target_part
        out = BytesIO()
        with ZipFile(BytesIO(book.blob)) as source, ZipFile(out, "w") as dest:
            for name in source.namelist():
                content = source.read(name)
                if name == "xl/worksheets/sheet1.xml":
                    assert b"5410" in content
                    content = content.replace(b"5410", b"9000")
                dest.writestr(name, content)
        book.blob = out.getvalue()


@pytest.mark.parametrize("fault", ["chart", "workbook", "notes"])
def test_untouched_slide_dependencies_are_checked_before_capture(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fault: str
) -> None:
    from coscribe.tools.office.pptx.engine.panel_check import PanelCheck

    from .test_deck_engine_native import _CHART

    other = _page(body=_CHART + '<desc id="notes">Sales note</desc>')
    deck = _deck(tmp_path, ("01.svg", _page()), ("02.svg", other))
    original = PanelCheck.capture

    def damaged(check, prs):
        slide = prs.slides[1]
        damage_dependency(slide, fault)
        original(check, prs)

    before = _snapshot(tmp_path)
    with monkeypatch.context() as patch:
        patch.setattr(PanelCheck, "capture", damaged)
        with pytest.raises(SectionError, match="collateral"):
            _save(deck)
    assert _snapshot(tmp_path) == before
    assert _save(deck)["receipt"]["collateral"] == []


def test_full_hd_spacing_survives_edit_and_history_on_another_slide(tmp_path: Path) -> None:
    first = _page().replace("1280 720", "1920 1080")
    second = first.replace("<text ", '<text letter-spacing="2" ')
    deck = _deck(tmp_path, ("01.svg", first), ("02.svg", second))

    def spacing() -> int:
        slide = Presentation(deck).slides[1]
        [run] = slide.shapes[0].element.xpath(".//a:rPr[@spc]")
        return int(run.get("spc"))

    assert spacing() == 150
    assert _save(deck)["receipt"]["requested"] == ["text slide 1 object title"]
    assert spacing() == 100
    step_history(deck, -1, resource_root=tmp_path)
    assert spacing() == 150
    step_history(deck, 1, resource_root=tmp_path)
    assert spacing() == 100


@pytest.mark.parametrize("edit", ["line", "cell"])
def test_line_identity_survives_endpoint_and_neighbouring_cell_edits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, edit: str
) -> None:
    from coscribe_pptx.text_box import EMU_PER_PX

    from coscribe.tools.office.pptx.engine.panel_check import PanelCheck

    section = """<section>
      <table id="grid" style="left:160px;top:160px;width:1030px;height:300px;font-size:32px">
        <tr><th>Name</th><th>Value</th></tr><tr><td>Cell to edit</td><td>Other</td></tr>
      </table>
      <x-shape id="rule" data-shape="line"
        style="left:400px;top:500px;width:600px;height:0px;border:6px solid #C2410C"/>
      <x-shape data-shape="line"
        style="left:400px;top:800px;width:600px;height:0px;border:6px solid #C2410C"/>
    </section>"""
    deck = _deck(tmp_path, ("01.html", section))
    parts = slide_parts(deck, 0, tmp_path, bind_objects=True)
    if edit == "line":
        source = parts["source"].replace("height:0px", "height:200px", 1)
        requested = "edit slide 1 object rule"
    else:
        source = parts["source"].replace("Cell to edit", "Edited")
        requested = "text slide 1 object grid"

    def save():
        return save_slide(
            deck, 0, source=source, version=parts["version"], resource_root=tmp_path, removed_ids=[]
        )

    original = PanelCheck.capture

    def wrong_endpoint(check, prs):
        other = prs.slides[0].shapes[2]
        other.height += 1
        original(check, prs)

    before = _snapshot(tmp_path)
    with monkeypatch.context() as patch:
        patch.setattr(PanelCheck, "capture", wrong_endpoint)
        with pytest.raises(SectionError, match="collateral"):
            save()
    assert _snapshot(tmp_path) == before

    old = Presentation(deck).slides[0].shapes
    receipt = save()["receipt"]
    assert receipt["requested"] == [requested]
    assert receipt["collateral"] == []
    table, line, neighbour = Presentation(deck).slides[0].shapes
    assert table.table.cell(1, 0).text == ("Edited" if edit == "cell" else "Cell to edit")
    assert neighbour.element.spPr.xml == old[2].element.spPr.xml
    if edit == "line":
        assert line.height == 200 * EMU_PER_PX
    else:
        assert line.element.spPr.xml == old[1].element.spPr.xml


@pytest.mark.parametrize("edit", ["chart", "notes"])
def test_explicit_slide_dependency_edit_uses_the_submitted_values(
    tmp_path: Path, edit: str
) -> None:
    from .test_deck_engine_native import _CHART

    page = _page(body=_CHART + '<desc id="notes">Sales note</desc>')
    deck = _deck(tmp_path, ("01.svg", page))
    parts = slide_parts(deck, 0, tmp_path, bind_objects=True)
    old, new = ("5410", "5411") if edit == "chart" else ("Sales note", "New note")
    result = save_slide(
        deck,
        0,
        source=parts["source"].replace(old, new),
        version=parts["version"],
        resource_root=tmp_path,
        removed_ids=[],
    )
    assert result["receipt"]["collateral"] == []
    slide = Presentation(deck).slides[0]
    assert slide.notes_slide.notes_text_frame.text == (
        "New note" if edit == "notes" else "Sales note"
    )
    assert slide.shapes[1].chart.series[0].values[0] == (5411 if edit == "chart" else 5410)


def test_picture_deletion_keeps_chart_bindings_and_notes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from pptx.oxml.ns import qn

    from coscribe.tools.office.pptx.engine.panel_check import PanelCheck

    photo = (
        '<img id="photo" src="assets/photo.png" style="left:30px;top:30px;width:80px;height:60px"/>'
    )
    first = """<x-chart id="first" style="left:120px;top:150px;width:750px;height:500px">
        {"type":"column","categories":["A","B"],"series":[{"name":"Sales","values":[11,21]}]}
        </x-chart>"""
    second = (
        first.replace('"first"', '"second"').replace("120px", "940px").replace("11,21", "33,43")
    )
    section = f"<section>{photo}{first}{second}<aside>Keep this note</aside></section>"
    deck = _deck(tmp_path, ("01.html", section))
    parts = slide_parts(deck, 0, tmp_path, bind_objects=True)
    assert photo in parts["source"]

    def save():
        return save_slide(
            deck,
            0,
            source=parts["source"].replace(photo, ""),
            version=parts["version"],
            resource_root=tmp_path,
            removed_ids=["photo"],
        )

    def ids(slide):
        return [ref.get(qn("r:id")) for ref in slide.element.xpath(".//c:chart")]

    old_ids = ids(Presentation(deck).slides[0])
    capture = PanelCheck.capture

    def swapped(check, prs):
        slide = prs.slides[0]
        assert ids(slide) != old_ids
        a, b = slide.element.xpath(".//c:chart")
        rid = qn("r:id")
        a.attrib[rid], b.attrib[rid] = b.attrib[rid], a.attrib[rid]
        capture(check, prs)

    before = _snapshot(tmp_path)
    with monkeypatch.context() as patch:
        patch.setattr(PanelCheck, "capture", swapped)
        with pytest.raises(SectionError, match="chart or notes"):
            save()
    assert _snapshot(tmp_path) == before

    receipt = save()["receipt"]
    assert receipt["requested"] == ["delete slide 1 object photo"]
    assert receipt["collateral"] == []
    slide = Presentation(deck).slides[0]
    assert ids(slide) != old_ids
    assert [s.chart.series[0].values[0] for s in slide.shapes] == [11, 33]
    assert slide.notes_slide.notes_text_frame.text == "Keep this note"


def test_title_edit_does_not_authorize_a_table_cell_change(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coscribe.tools.office.pptx.engine.panel_check import PanelCheck

    from .test_deck_sections_objects import TABLE

    deck = _deck(tmp_path, ("01.html", TABLE.replace("Results", "第三季度汇报")))
    capture = PanelCheck.capture

    def corrupted(check, prs):
        cell = prs.slides[0].shapes[1].table.cell(1, 1)
        assert cell.text == "5,410"
        cell.text = "9,999"
        capture(check, prs)

    before = _snapshot(tmp_path)
    with monkeypatch.context() as patch:
        patch.setattr(PanelCheck, "capture", corrupted)
        with pytest.raises(SectionError, match="collateral"):
            _save(deck)
    assert _snapshot(tmp_path) == before
    receipt = _save(deck)["receipt"]
    assert receipt["requested"] == ["text slide 1 object title"]
    assert receipt["collateral"] == []
    assert Presentation(deck).slides[0].shapes[1].table.cell(1, 1).text == "5,410"


@pytest.mark.parametrize("picture", ["existing", "template", "replacement"])
def test_picture_bytes_are_bound_before_capture(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, picture: str
) -> None:
    from io import BytesIO

    from PIL import Image
    from pptx.opc.constants import RELATIONSHIP_TYPE as RT

    from coscribe.tools.office.pptx.engine.panel_check import PanelCheck

    if picture == "template":
        _template(tmp_path / "t.pptx")
        deck = _build(tmp_path, _page('data-template-slide="1"'))
    else:
        section = """<section>
        <h1 id="title" style="left:60px;top:60px;width:800px;height:95px">第三季度汇报</h1>
        <img id="photo" src="assets/photo.png" style="left:30px;top:300px;width:80px;height:60px"/>
        </section>"""
        deck = _deck(tmp_path, ("01.html", section))

    def image(prs):
        [rel] = [rel for rel in prs.slides[0].part.rels.values() if rel.reltype == RT.IMAGE]
        return rel.target_part

    expected = image(Presentation(deck)).blob
    if picture == "replacement":
        target = tmp_path / "pages" / "assets" / "other.png"
        Image.new("RGB", (96, 44), "green").save(target)
        expected = target.read_bytes()

    def save():
        if picture != "replacement":
            return _save(deck)
        parts = slide_parts(deck, 0, tmp_path, bind_objects=True)
        return save_slide(
            deck,
            0,
            source=parts["source"].replace("photo.png", "other.png"),
            resource_root=tmp_path,
            version=parts["version"],
            removed_ids=[],
        )

    capture = PanelCheck.capture

    def wrong_bytes(check, prs):
        data = BytesIO()
        Image.new("RGB", (96, 44), "red").save(data, "PNG")
        part = image(prs)
        assert part.blob == expected
        part._blob = data.getvalue()
        capture(check, prs)

    before = _snapshot(tmp_path)
    with monkeypatch.context() as patch:
        patch.setattr(PanelCheck, "capture", wrong_bytes)
        with pytest.raises(SectionError, match="picture"):
            save()
    assert _snapshot(tmp_path) == before
    receipt = save()["receipt"]
    assert receipt["requested"] and not receipt["collateral"]
    assert image(Presentation(deck)).blob == expected


@pytest.mark.parametrize("fault", ["position", "emphasis", "ignored"])
def test_submitted_text_box_includes_geometry_and_run_format(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fault: str
) -> None:
    from coscribe.tools.office.pptx.engine.panel_check import PanelCheck

    section = """<section>
      <h1 id="title" style="left:60px;top:60px;width:800px;height:95px">Heading</h1>
      <p id="body" style="left:120px;top:300px;width:650px;height:150px">Keep <b>this</b></p>
    </section>"""
    deck = _deck(tmp_path, ("01.html", section))
    parts = slide_parts(deck, 0, tmp_path, bind_objects=True)
    submitted = parts["source"].replace("Heading", "Revised")
    if fault == "ignored":
        submitted = submitted.replace("left:120px", "left:200px").replace("<b>this</b>", "this")

    def save():
        return save_slide(
            deck,
            0,
            source=submitted,
            version=parts["version"],
            resource_root=tmp_path,
            removed_ids=[],
        )

    prior = Presentation(deck).slides[0].shapes[1]
    capture = PanelCheck.capture

    def damage(check, prs):
        other = prs.slides[0].shapes[1]
        if fault == "position":
            other.left += 1
        elif fault == "emphasis":
            run = other.text_frame.paragraphs[0].runs[-1]
            assert run.font.bold
            run.font.bold = False
        else:
            assert prior.left != other.left
            other.left = prior.left
        capture(check, prs)

    before = _snapshot(tmp_path)
    with monkeypatch.context() as patch:
        patch.setattr(PanelCheck, "capture", damage)
        with pytest.raises(SectionError, match="collateral.*body"):
            save()
    assert _snapshot(tmp_path) == before
    assert not save()["receipt"]["collateral"]
    saved = Presentation(deck).slides[0].shapes[1]
    assert (saved.left != prior.left) == (fault == "ignored")
    assert bool(saved.text_frame.paragraphs[0].runs[-1].font.bold) == (fault != "ignored")


@pytest.mark.parametrize("fault", ["nested", "photo", "chart"])
def test_title_edit_preserves_non_text_drawings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fault: str
) -> None:
    from coscribe.tools.office.pptx.engine.panel_check import PanelCheck

    section = """<section>
      <h1 id="title" style="left:60px;top:60px;width:800px;height:95px">第三季度汇报</h1>
      <svg id="nested" style="left:80px;top:300px;width:600px;height:120px" viewBox="0 0 600 120">
        <rect width="600" height="120" fill="#FFFFFF"/>
        <text x="40" y="80" font-size="48">Keep this label</text>
      </svg>
      <img id="photo" src="assets/photo.png" style="left:80px;top:480px;width:192px;height:88px"/>
      <x-chart id="chart" style="left:800px;top:300px;width:750px;height:500px">
        {"type":"column","categories":["A","B"],"series":[{"name":"Sales","values":[11,21]}]}
      </x-chart>
    </section>"""
    deck = _deck(tmp_path, ("01.html", section))
    capture = PanelCheck.capture

    def damage(check, prs):
        slide = prs.slides[0]
        if fault == "nested":
            [label] = slide.element.xpath('.//a:t[text()="Keep this label"]')
            label.text = "Changed"
        else:
            slide.shapes[-2 if fault == "photo" else -1].left += 1
        capture(check, prs)

    before = _snapshot(tmp_path)
    with monkeypatch.context() as patch:
        patch.setattr(PanelCheck, "capture", damage)
        with pytest.raises(SectionError, match=f"collateral.*{fault}"):
            _save(deck)
    assert _snapshot(tmp_path) == before
    assert _save(deck)["receipt"]["requested"] == ["text slide 1 object title"]
    saved = Presentation(deck).slides[0]
    assert saved.element.xpath('.//a:t[text()="Keep this label"]')
    assert saved.shapes[-2].left == 80 * 6350
    assert saved.shapes[-1].left == 800 * 6350


@pytest.mark.parametrize("target", [0, 1], ids=["title-slide", "other-slide"])
def test_a_template_link_cannot_be_redirected_before_capture(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, target: int
) -> None:
    from pptx.opc.constants import RELATIONSHIP_TYPE as RT

    from coscribe.tools.office.pptx.engine.panel_check import PanelCheck

    template = tmp_path / "t.pptx"
    _template(template)
    original = Presentation(template)
    url = "https://example.com/original"
    original.slides[0].shapes[-1].click_action.hyperlink.address = url
    original.save(template)
    page = _page('data-template-slide="1"')
    deck = _build(tmp_path, page, page.replace("第三季度汇报", "Other"))

    def link(prs):
        [rel] = [r for r in prs.slides[target].part.rels.values() if r.reltype == RT.HYPERLINK]
        return rel

    capture = PanelCheck.capture

    def redirect(check, prs):
        rel = link(prs)
        assert rel.target_ref == url
        part = prs.slides[target].part
        part.drop_rel(rel.rId)
        new_id = part.relate_to("https://example.com/wrong", RT.HYPERLINK, is_external=True)
        assert new_id == rel.rId and link(prs).target_ref != url
        capture(check, prs)

    before = _snapshot(tmp_path)
    with monkeypatch.context() as patch:
        patch.setattr(PanelCheck, "capture", redirect)
        with pytest.raises(SectionError, match=f"collateral.*link.*slide {target + 1}"):
            _save(deck)
    assert _snapshot(tmp_path) == before
    assert _save(deck)["receipt"]["requested"] == ["text slide 1 object title"]
    assert link(Presentation(deck)).target_ref == url

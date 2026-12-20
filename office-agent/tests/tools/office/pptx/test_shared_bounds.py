"""The native copy writer and the in-place app writer agree on exact fields."""

from io import BytesIO
from pathlib import Path
from typing import Any
from zipfile import ZipFile, ZipInfo

import pytest
from coscribe_pptx import EditOperation, StaleRevision, edit_deck, inspect_deck
from pptx import Presentation
from pptx.util import Inches

from .helpers import _tools_by_name


@pytest.fixture
def deck(tmp_path: Path) -> Path:
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    for x in (1, 6):
        box = slide.shapes.add_textbox(Inches(x), Inches(1), Inches(2), Inches(1))
        box.name = "Repeated"
        box.text = "Label"
    path = tmp_path / "boxes.pptx"
    prs.save(path)
    return path


def _move(data: bytes) -> Any:
    from coscribe_pptx import Bounds

    snapshot = inspect_deck(data, include_bounds=True)
    slide = snapshot.slides[0]
    shape = slide.objects[0]
    assert "bounds" in shape.actions
    assert shape.bounds_emu == Bounds(914400, 914400, 1828800, 914400)
    op = EditOperation(slide.id, "bounds", shape.id, bounds_emu=Bounds(left=0, width=2743200))
    result = edit_deck(data, snapshot.revision, [op])
    with pytest.raises(StaleRevision):
        edit_deck(result.data, snapshot.revision, [op])
    return result


def test_same_bounds_and_receipt(deck: Path) -> None:
    original = deck.read_bytes()
    result = _move(original)
    assert deck.read_bytes() == original
    app = _tools_by_name(deck.parent)["EditShape"](
        path=deck.name, slide=1, shape_index=0, left_in=0, width_in=3
    )
    assert (
        app["receipt"]["requested"]
        == result.receipt["requested"]
        == [
            "left slide 1 shape 2",
            "width slide 1 shape 2",
        ]
    )
    for data in [result.data, deck.read_bytes()]:
        a, b = Presentation(BytesIO(data)).slides[0].shapes
        assert (a.left, a.top, a.width, a.height) == (0, 914400, 2743200, 914400)
        assert (b.left, b.top, b.width, b.height) == (5486400, 914400, 1828800, 914400)
        assert a.text == b.text == "Label"


@pytest.mark.parametrize("engine", [True, False])
def test_refuse_unrequested_move(deck: Path, monkeypatch: pytest.MonkeyPatch, engine: bool) -> None:
    before = deck.read_bytes()
    write = ZipFile.writestr

    def damage(z: ZipFile, member: str | ZipInfo, data: bytes, *args: Any, **kw: Any) -> None:
        name = member.filename if isinstance(member, ZipInfo) else member
        if name == "ppt/slides/slide1.xml":
            assert data.count(b'x="5486400"') == 1
            data = data.replace(b'x="5486400"', b'x="5486401"')
        write(z, member, data, *args, **kw)

    monkeypatch.setattr(ZipFile, "writestr", damage)
    with pytest.raises(ValueError, match="left slide 1 shape 3"):
        if engine:
            _move(before)
        else:
            _tools_by_name(deck.parent)["EditShape"](
                path=deck.name, slide=1, shape_index=0, left_in=0, width_in=3
            )
    assert deck.read_bytes() == before


@pytest.mark.parametrize("lock", ["noMove", "noResize", "noChangeAspect"])
def test_locked_or_inherited_frame_not_offered(deck: Path, lock: str) -> None:
    from coscribe_pptx import Bounds
    from pptx.oxml import parse_xml
    from pptx.oxml.ns import nsdecls

    prs = Presentation(deck)
    shape = prs.slides[0].shapes[0]
    shape._element.xpath("./p:nvSpPr/p:cNvSpPr")[0].append(
        parse_xml(f'<a:spLocks {nsdecls("a")} {lock}="1"/>')
    )
    prs.slides.add_slide(prs.slide_layouts[0])
    prs.save(deck)
    data = deck.read_bytes()
    snapshot = inspect_deck(data, include_bounds=True)
    for page in snapshot.slides:
        obj = page.objects[0]
        assert "bounds" not in obj.actions and obj.bounds_emu is None
        with pytest.raises(ValueError, match="unsupported object"):
            edit_deck(
                data,
                snapshot.revision,
                [EditOperation(page.id, "bounds", obj.id, bounds_emu=Bounds(top=1))],
            )
    assert deck.read_bytes() == data

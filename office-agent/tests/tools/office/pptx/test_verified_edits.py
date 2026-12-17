"""Requested fields, save consequences and collateral changes in a native PPTX (#1549)."""

from datetime import datetime
from io import BytesIO
from pathlib import Path
from typing import Any
from zipfile import ZipFile, ZipInfo

import pytest
from coscribe_pptx import EditOperation, edit_deck, inspect_deck
from pptx import Presentation
from pptx.util import Inches

from .helpers import _tools_by_name


@pytest.fixture
def deck(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr("shutil.which", lambda name: None)
    path = tmp_path / "review.pptx"
    prs = Presentation()
    prs.core_properties.modified = datetime(2026, 1, 1)
    # The same shape ID on different slides and an adjacent cell in the
    # same table rule out granting a whole XML part to the requested edit.
    for title in ("Before", "Appendix"):
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        slide.shapes.add_textbox(0, 0, Inches(4), Inches(1)).text = title
        slide.notes_slide.notes_text_frame.text = f"Notes for {title}"
    table = prs.slides[0].shapes.add_table(1, 2, 0, Inches(1), Inches(3), Inches(1)).table
    table.cell(0, 0).text = "Sales"
    table.cell(0, 1).text = "100"
    prs.save(path)
    return path


def _change_member(patch: pytest.MonkeyPatch, member: str, old: bytes, new: bytes) -> None:
    # Inject into the serialized candidate, after the tool has bound its targets.
    write = ZipFile.writestr

    def inject(archive: ZipFile, entry: str | ZipInfo, data: bytes, *args: Any, **kw: Any) -> None:
        if (entry.filename if isinstance(entry, ZipInfo) else entry) == member:
            assert data.count(old) == 1
            data = data.replace(old, new)
        write(archive, entry, data, *args, **kw)

    patch.setattr(ZipFile, "writestr", inject)


def _rename(deck: Path) -> dict[str, Any]:
    return _tools_by_name(deck.parent)["EditSlideText"](
        path=deck.name, slide=1, find="Before", replace="After"
    )


def _check_saved(data: bytes) -> None:
    first, second = Presentation(BytesIO(data)).slides
    assert first.shapes[0].text == "After"
    assert second.shapes[0].text == "Appendix"
    assert second.notes_slide.notes_text_frame.text == "Notes for Appendix"


def test_text_receipt_separates_the_save_timestamp(
    deck: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _change_member(monkeypatch, "docProps/core.xml", b"2026-01-01T", b"2026-01-02T")
    result = _rename(deck)
    _check_saved(deck.read_bytes())
    assert Presentation(deck).core_properties.modified == datetime(2026, 1, 2)
    assert result["receipt"] == {
        "requested": ["text slide 1 shape 2"],
        "allowed_consequences": ["modified docProps/core.xml"],
        "collateral": [],
    }


def test_shape_and_table_receipts_count_only_changed_fields(deck: Path) -> None:
    tools = _tools_by_name(deck.parent)
    shape = tools["EditShape"](path=deck.name, slide=1, shape_index=0, rotation=45)
    cell = tools["EditTableCell"](path=deck.name, slide=1, shape_index=1, row=0, col=1, text="125")
    same = tools["EditShape"](path=deck.name, slide=1, shape_index=0, rotation=45)
    shapes = Presentation(deck).slides[0].shapes
    assert shapes[0].rotation == 45
    assert [c.text for c in shapes[1].table.rows[0].cells] == ["Sales", "125"]
    assert shape["receipt"]["requested"] == ["rotation slide 1 shape 2"]
    assert cell["receipt"]["requested"] == ["cell slide 1 shape 3 row 0 col 1"]
    assert same["receipt"]["requested"] == []


_MASTER = (
    "ppt/slideMasters/slideMaster1.xml",
    b'<a:schemeClr val="bg1"/>',
    b'<a:schemeClr val="bg2"/>',
)


@pytest.mark.parametrize(
    "fault, detail",
    [
        (("ppt/slides/slide2.xml", b"Appendix", b"Rewritten"), "text slide 2 shape 2"),
        (("ppt/slides/slide1.xml", b">After<", b">Wrong<"), "text slide 1 shape 2"),
        (("ppt/slides/slide1.xml", b'cx="3657600"', b'cx="1234567"'), "width slide 1 shape 2"),
        (_MASTER, "slideMaster1.xml"),
        (
            ("ppt/slideLayouts/slideLayout7.xml", b'name="Blank"', b'name="Other"'),
            "slideLayout7.xml",
        ),
        (("ppt/theme/theme1.xml", b'val="4F81BD"', b'val="AABBCD"'), "theme1.xml"),
        (("ppt/notesSlides/notesSlide2.xml", b"Notes for Appendix", b"Lost"), "notesSlide2.xml"),
        (("ppt/slides/slide1.xml", b">Sales<", b">Lost<"), "cell slide 1 shape 3 row 0 col 0"),
    ],
)
def test_staged_collateral_change_refuses_the_save(
    deck: Path, monkeypatch: pytest.MonkeyPatch, fault: tuple[str, bytes, bytes], detail: str
) -> None:
    original = deck.read_bytes()
    with monkeypatch.context() as patch:
        _change_member(patch, *fault)
        with pytest.raises(ValueError, match="collateral") as refused:
            _rename(deck)
    assert detail in str(refused.value)
    assert deck.read_bytes() == original
    assert list(deck.parent.iterdir()) == [deck]
    _rename(deck)
    _check_saved(deck.read_bytes())


def test_imported_deck_engine_rejects_a_rewritten_master_before_returning_bytes(
    deck: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    original = deck.read_bytes()
    snapshot = inspect_deck(original)
    page = snapshot.slides[0]
    operation = EditOperation(page.id, "text", page.objects[0].id, "After")
    with monkeypatch.context() as patch:
        _change_member(patch, *_MASTER)
        with pytest.raises(ValueError, match="collateral.*slideMaster1.xml"):
            edit_deck(original, snapshot.revision, [operation])
    result = edit_deck(original, snapshot.revision, [operation])
    _check_saved(result.data)
    assert result.receipt == {
        "requested": ["text slide 1 shape 2"],
        "allowed_consequences": [],
        "collateral": [],
    }

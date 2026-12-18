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


def test_public_comparison_uses_original_ids_and_matches_both_writers(deck: Path) -> None:
    from coscribe_pptx.verification import Target, compare

    prs = Presentation(deck)
    refs = prs._element.sldIdLst
    refs.insert(0, refs[-1])
    prs.save(deck)
    source = deck.read_bytes()
    snapshot = inspect_deck(source)
    page = snapshot.slides[1]
    target = Target(page.id, 2, "text")
    result = edit_deck(source, snapshot.revision, [EditOperation(page.id, "text", 2, "After")])
    app = _tools_by_name(deck.parent)["EditSlideText"](
        path=deck.name, slide=2, find="Before", replace="After"
    )
    for candidate in (result.data, deck.read_bytes()):
        diff = compare(source, candidate, [target])
        assert diff.requested == result.receipt["requested"] == app["receipt"]["requested"]
        assert diff.requested == ["text slide 2 shape 2"]
        assert diff.allowed == diff.collateral == diff.unverified == []
        assert compare(source, candidate).collateral == diff.requested
    assert compare(source, source, [target]).unchanged == ["text slide 2 shape 2"]


def test_read_only_compare_reports_collateral_and_unknown_target_together(deck: Path) -> None:
    from coscribe_pptx.verification import Target, compare

    source = deck.read_bytes()
    prs = Presentation(deck)
    table = prs.slides[0].shapes[1].table
    table.cell(0, 0).text = "Changed"
    table.cell(0, 1).text = "125"
    prs.slides[1].shapes[0].text = "Surprise"
    output = BytesIO()
    prs.save(output)
    scope = [
        Target(prs.slides[0].slide_id, 3, "cell", row=0, col=1),
        Target(2, 2, "text"),  # Page number 2 is not a slide ID.
    ]
    diff = compare(source, output.getvalue(), scope)
    assert diff.requested == ["cell slide 1 shape 3 row 0 col 1"]
    assert diff.collateral == ["cell slide 1 shape 3 row 0 col 0", "text slide 2 shape 2"]
    assert diff.unverified and "slide ID 2" in diff.unverified[0]
    assert deck.read_bytes() == source


def test_dropped_plan_cannot_be_approved_by_either_writer(
    deck: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = deck.read_bytes()
    page = inspect_deck(source)
    _change_member(monkeypatch, "ppt/slides/slide1.xml", b">After<", b">Before<")
    with pytest.raises(ValueError, match="collateral.*text slide 1 shape 2"):
        _rename(deck)
    with pytest.raises(ValueError, match="collateral.*text slide 1 shape 2"):
        edit_deck(source, page.revision, [EditOperation(page.slides[0].id, "text", 2, "After")])
    assert deck.read_bytes() == source


def test_ambiguous_shape_leaves_target_unverified_and_checks_other_parts(deck: Path) -> None:
    from coscribe_pptx.verification import Target, compare

    source = deck.read_bytes()
    prs = Presentation(deck)
    slide = prs.slides[0]
    slide.shapes[1]._element.xpath(".//p:cNvPr")[0].set("id", "2")
    prs.slides[1].shapes[0].text = "Changed"
    output = BytesIO()
    prs.save(output)
    result = compare(source, output.getvalue(), [Target(slide.slide_id, 2, "text")])
    assert result.unverified == ["Ambiguous shape ID at slide 1 shape 2"]
    assert result.requested == result.unchanged == []
    assert result.collateral == ["text slide 2 shape 2"]


def test_comparison_does_not_grant_missing_objects_or_package_parts(deck: Path) -> None:
    from coscribe_pptx.verification import Target, compare

    original = deck.read_bytes()
    sid = inspect_deck(original).slides[0].id
    with pytest.raises(ValueError, match="field"):
        Target(sid, 2, "ppt/slides/slide1.xml")
    with pytest.raises(ValueError, match="row"):
        Target(sid, 3, "cell", row=0, col=-1)
    report = compare(
        original,
        original,
        [Target(sid, 9, "text"), Target(sid, 3, "cell", 0, 8), Target(sid, 3, "text")],
    )
    assert report.requested == report.unchanged == []
    assert len(report.unverified) == 3


def test_implicit_rotation_is_unchanged_on_the_same_shape(deck: Path) -> None:
    from coscribe_pptx.verification import Target, compare

    source = deck.read_bytes()
    target = Target(inspect_deck(source).slides[0].id, 2, "rotation")
    result = compare(source, source, [target])
    assert result.unchanged == ["rotation slide 1 shape 2"]
    assert result.requested == result.unverified == []

    prs = Presentation(deck)
    shape = prs.slides[0].shapes[0]._element
    shape.getparent().remove(shape)
    candidate = BytesIO()
    prs.save(candidate)
    missing = compare(source, candidate.getvalue(), [target])
    assert missing.unchanged == []
    assert missing.unverified and missing.collateral


def test_public_comparison_follows_slide_ids_when_candidate_parts_swap(deck: Path) -> None:
    from coscribe_pptx.verification import Target, compare

    source = deck.read_bytes()
    target = Target(inspect_deck(source).slides[0].id, 2, "text")
    prs = Presentation(deck)
    refs = prs._element.sldIdLst
    refs.insert(0, refs[-1])
    # Reading slides renumbers the parts. Both pages have a shape numbered 2.
    prs.slides[0].shapes[0].text = "Changed appendix"
    output = BytesIO()
    prs.save(output)
    result = compare(source, output.getvalue(), [target])
    assert result.requested == []
    assert result.unchanged == ["text slide 1 shape 2"]
    assert "text slide 2 shape 2" in result.collateral
    assert "ppt/presentation.xml" in result.collateral

    prs.slides[1].shapes[0].text = "Changed target"
    output = BytesIO()
    prs.save(output)
    result = compare(source, output.getvalue(), [target])
    assert result.requested == ["text slide 1 shape 2"]
    assert "text slide 2 shape 2" in result.collateral


def test_inserted_slide_does_not_inherit_the_moved_slides_target(deck: Path) -> None:
    from coscribe_pptx.verification import Target, compare

    source = deck.read_bytes()
    target = Target(inspect_deck(source).slides[0].id, 2, "text")
    prs = Presentation(deck)
    new = prs.slides.add_slide(prs.slide_layouts[6])
    new.shapes.add_textbox(0, 0, Inches(4), Inches(1)).text = "Added"
    refs = prs._element.sldIdLst
    refs.insert(0, refs[-1])
    output = BytesIO()
    prs.save(output)
    moved = Presentation(BytesIO(output.getvalue()))
    assert moved.slides[0].shapes[0].text == "Added"
    output = BytesIO()
    moved.save(output)
    report = compare(source, output.getvalue(), [target])
    assert report.requested == []
    assert report.unchanged == ["text slide 1 shape 2"]
    assert "added slide ppt/slides/slide1.xml" in report.collateral

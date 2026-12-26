"""Requested fields, save consequences and collateral changes in a native PPTX (#1549)."""

import re
from collections.abc import Callable
from datetime import datetime
from io import BytesIO
from pathlib import Path
from typing import Any
from zipfile import ZipFile, ZipInfo

import pytest
from coscribe_pptx import EditOperation, edit_deck, inspect_deck, verification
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


_BOX = dict(left_in=0, top_in=2, width_in=2, height_in=1)
_DIRECT = [
    ("DeleteSlide", {}, "slide list"),
    ("DuplicateSlide", {}, "slide list"),
    ("MoveSlide", dict(new_position=2), "slide list"),
    ("AddShape", dict(shape_type="RIGHT_ARROW", **_BOX), "slide 1 shape 5"),
    ("DeleteShape", dict(shape_index=0), "slide 1 shape 2"),
    (
        "CopyShapeFormat",
        dict(source="0", targets=["2"], parts=["size"]),
        "width slide 1 shape 4",
    ),
    ("AddFormula", dict(latex="x^2", **_BOX), "slide 1 shape 5"),
    (
        "MergeTableCells",
        dict(shape_index=1, start_row=0, start_col=0, end_row=0, end_col=1),
        "slide 1 shape 3",
    ),
    (
        "AddSlideChart",
        dict(chart_type="bar", data="| Year | Sales |\n| --- | --- |\n| Q1 | 10 |\n"),
        "slide 1 shape 5",
    ),
    ("AddLink", dict(shape_index=0, url="https://example.com"), "link slide 1 shape 2"),
]


@pytest.mark.parametrize("tool,arguments,location", _DIRECT)
def test_slide_and_shape_writes_verify_only_their_targets(
    deck: Path, monkeypatch: pytest.MonkeyPatch, tool: str, arguments: dict[str, Any], location: str
) -> None:
    prs = Presentation(deck)
    prs.slides[0].shapes.add_textbox(0, 0, Inches(2), Inches(1)).text = "Neighbor"
    prs.save(deck)
    before = deck.read_bytes()
    write = _tools_by_name(deck.parent)[tool]
    if tool == "MoveSlide":
        fault = _MASTER
    elif location == "slide list":
        fault = ("ppt/slides/slide2.xml", b">Appendix<", b">Lost<")
    else:
        other = b">Before<" if tool == "CopyShapeFormat" else b">Neighbor<"
        fault = ("ppt/slides/slide1.xml", other, b">Lost<")
    with monkeypatch.context() as patch:
        _change_member(patch, *fault)
        with pytest.raises(ValueError, match="collateral"):
            write(path=deck.name, slide=1, **arguments)
    assert deck.read_bytes() == before
    assert list(deck.parent.iterdir()) == [deck]

    result = write(path=deck.name, slide=1, **arguments)
    assert result["receipt"]["requested"] == [location]
    assert result["receipt"]["collateral"] == []
    saved = Presentation(deck)
    assert saved.slides[-1 if tool != "MoveSlide" else 0].shapes[0].text == "Appendix"
    assert saved.slides[-1 if tool != "MoveSlide" else 0].notes_slide.notes_text_frame.text == (
        "Notes for Appendix"
    )


@pytest.mark.parametrize(
    "tool,arguments",
    [("DeleteSlide", {}), ("AddAnimation", dict(shape_index=0, animation="fade"))],
)
def test_slide_edit_refuses_if_someone_else_saves_during_staging(
    deck: Path, monkeypatch: pytest.MonkeyPatch, tool: str, arguments: dict[str, Any]
) -> None:
    from pptx.presentation import Presentation as Deck

    other = Presentation(deck)
    other.slides[1].shapes[0].text = "Someone else's change"
    saved = BytesIO()
    other.save(saved)
    save = Deck.save

    def interleave(prs: Deck, path: str) -> None:
        save(prs, path)
        deck.write_bytes(saved.getvalue())

    monkeypatch.setattr(Deck, "save", interleave)
    with pytest.raises(ValueError, match="changed"):
        _tools_by_name(deck.parent)[tool](path=deck.name, slide=1, **arguments)
    assert deck.read_bytes() == saved.getvalue()


def test_retargeting_a_link_can_reuse_its_relationship_id(deck: Path) -> None:
    link = _tools_by_name(deck.parent)["AddLink"]
    link(path=deck.name, slide=1, shape_index=0, url="https://example.com/old")
    for requested in (["link slide 1 shape 2"], []):
        result = link(path=deck.name, slide=1, shape_index=0, url="https://example.com/new")
        assert result["receipt"]["requested"] == requested
    shape = Presentation(deck).slides[0].shapes[0]
    assert shape.click_action.hyperlink.address == "https://example.com/new"


def test_duplicating_after_deletion_does_not_reuse_a_surviving_part_name(deck: Path) -> None:
    tools = _tools_by_name(deck.parent)
    tools["DeleteSlide"](path=deck.name, slide=1)
    tools["DuplicateSlide"](path=deck.name, slide=1)
    first, second = Presentation(deck).slides
    assert first.shapes[0].text == second.shapes[0].text == "Appendix"
    assert first.slide_id != second.slide_id
    assert first.has_notes_slide and not second.has_notes_slide


def test_deleting_a_group_owns_its_members_but_not_its_neighbors(deck: Path) -> None:
    prs = Presentation(deck)
    group = prs.slides[0].shapes.add_group_shape()
    group.shapes.add_textbox(0, 0, Inches(1), Inches(1)).text = "Grouped"
    prs.save(deck)
    result = _tools_by_name(deck.parent)["DeleteShape"](path=deck.name, slide=1, shape_index=2)
    assert result["receipt"]["requested"] == [f"slide 1 shape {group.shape_id}"]
    assert len(Presentation(deck).slides[0].shapes) == 2


def test_save_plan_cannot_authorize_a_sibling_change(
    deck: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coscribe.tools.office.pptx.edit_commit import DeckEdit

    before = deck.read_bytes()
    prepare = DeckEdit.prepare

    def corrupt(edit: DeckEdit, inputs: dict[str, BytesIO], stage: Path) -> dict[str, Any]:
        edit.prs.slides[0].shapes[0].text = "Outside the merge"
        return prepare(edit, inputs, stage)

    monkeypatch.setattr(DeckEdit, "prepare", corrupt)
    with pytest.raises(ValueError, match="collateral.*text slide 1 shape 2"):
        _tools_by_name(deck.parent)["MergeTableCells"](
            path=deck.name, slide=1, shape_index=1, start_row=0, start_col=0, end_row=0, end_col=1
        )
    assert deck.read_bytes() == before


_MEDIA_AND_XML = [
    ("AddSlideImage", dict(image_path="new.png"), ["slide 1 shape 5"]),
    ("ReplaceImage", dict(shape_index=2, image_path="new.png"), ["image slide 1 shape 4"]),
    ("CropImage", dict(shape_index=2, crop_left=0.1), ["crop slide 1 shape 4"]),
    ("AddIcon", dict(icon_name="check"), ["slide 1 shape 5"]),
    ("RecolorIcon", dict(shape_index=2, color="112233"), ["image slide 1 shape 4"]),
    ("SetSlideBackground", dict(image_path="new.png"), ["slide 1 shape 5"]),
    ("AddTextBackdrop", {}, ["slide 1 shape 5"]),
    ("AddShapeEffect", dict(shape_index=0, effect="shadow"), ["effect slide 1 shape 2"]),
    ("AddAnimation", dict(shape_index=0, animation="fade"), ["timing slide 1"]),
    ("EditSlideXml", dict(shape_index=0, xpath="//a:t", new_text="After"), ["slide 1 shape 2"]),
    ("SetSpeakerNotes", dict(notes="New notes"), ["ppt/notesSlides/notesSlide1.xml"]),
    ("SetTransition", dict(transition="morph"), ["transition slide 1"]),
    ("AddAudio", dict(audio_path="clip.wav"), ["slide 1 shape 5", "timing slide 1"]),
    ("AddVideo", dict(video_path="clip.mp4", **_BOX), ["slide 1 shape 5", "timing slide 1"]),
    ("EditThemeColors", dict(colors="accent1=0F6B5C"), ["ppt/theme/theme1.xml"]),
]


@pytest.mark.parametrize("tool,arguments,targets", _MEDIA_AND_XML)
@pytest.mark.parametrize("collateral", [True, False])
def test_media_and_xml_writes_check_staged_bytes(
    deck: Path,
    monkeypatch: pytest.MonkeyPatch,
    tool: str,
    arguments: dict[str, Any],
    targets: list[str],
    collateral: bool,
) -> None:
    from PIL import Image

    from .helpers import _make_test_png, _write_wav

    _make_test_png(deck.parent / "new.png")
    Image.new("RGB", (32, 32), "blue").save(deck.parent / "original.png")
    _write_wav(deck.parent / "clip.wav")
    (deck.parent / "clip.mp4").write_bytes(b"video")
    prs = Presentation(deck)
    prs.slides[0].shapes.add_picture(str(deck.parent / "original.png"), 0, 0)
    prs.save(deck)
    before = deck.read_bytes()
    write = _tools_by_name(deck.parent)[tool]
    args = arguments if tool == "EditThemeColors" else dict(slide=1, **arguments)
    if collateral:
        _change_member(monkeypatch, "ppt/slides/slide1.xml", b">Sales<", b">Lost<")
        with pytest.raises(ValueError, match="collateral"):
            write(path=deck.name, **args)
        assert deck.read_bytes() == before
    else:
        receipt = write(path=deck.name, **args)["receipt"]
        assert receipt["requested"] == targets
        assert receipt["collateral"] == []
        assert deck.read_bytes() != before
        shapes = Presentation(deck).slides[0].shapes
        assert next(s for s in shapes if s.has_table).table.cell(0, 0).text == "Sales"


def _rewrite(path: Path, change: Callable[[str, bytes], bytes], *, folders: bool = False) -> None:
    source = BytesIO(path.read_bytes())
    with ZipFile(source) as before, ZipFile(path, "w") as after:
        for folder in ("ppt/", "ppt/slides/") if folders else ():
            after.writestr(folder, b"")
        for name in before.namelist():
            after.writestr(name, change(name, before.read(name)))


def _indented(name: str, data: bytes) -> bytes:
    return data.replace(b"><", b">\n\t<") if name.endswith((".xml", ".rels")) else data


def _unused_types(name: str, data: bytes) -> bytes:
    extra = (
        b'<Default Extension="m4v" ContentType="video/mp4"/>'
        b'<Override PartName="/ppt/slides/slide99.xml" ContentType="application/xml"/></Types>'
    )
    return data.replace(b"</Types>", extra) if name == "[Content_Types].xml" else data


def _from_the_root(name: str, data: bytes) -> bytes:
    if not name.endswith(".rels"):
        return data
    data = data.replace(b'Target="ppt/', b'Target="/ppt/').replace(b'Target="../', b'Target="/ppt/')
    return data.replace(b'Target="slides/', b'TargetMode="Internal" Target="/ppt/slides/')


_WRITER_HABITS: dict[str, Callable[[Path], None]] = {
    "folder entries": lambda p: _rewrite(p, lambda _, data: data, folders=True),
    "line breaks between elements": lambda p: _rewrite(p, _indented),
    "declarations no part uses": lambda p: _rewrite(p, _unused_types),
    "link targets from the root": lambda p: _rewrite(p, _from_the_root),
}


@pytest.mark.parametrize("habit", _WRITER_HABITS)
@pytest.mark.parametrize(
    "tool, arguments, location",
    [
        (
            "EditSlideText",
            {"slide": 1, "find": "Before", "replace": "After"},
            "text slide 1 shape 2",
        ),
        ("EditShape", {"slide": 1, "shape_index": 0, "rotation": 45}, "rotation slide 1 shape 2"),
        (
            "EditTableCell",
            {"slide": 1, "shape_index": 1, "row": 0, "col": 1, "text": "125"},
            "cell slide 1 shape 3 row 0 col 1",
        ),
        ("SetSpeakerNotes", {"slide": 1, "notes": "New"}, "ppt/notesSlides/notesSlide1.xml"),
        ("DuplicateSlide", {"slide": 2}, "slide list"),
    ],
)
def test_how_another_program_wrote_the_file_does_not_refuse_an_edit(
    deck: Path, habit: str, tool: str, arguments: dict[str, Any], location: str
) -> None:
    _WRITER_HABITS[habit](deck)
    result = _tools_by_name(deck.parent)[tool](path=deck.name, **arguments)
    assert result["receipt"]["requested"] == [location]
    assert result["receipt"]["collateral"] == []


@pytest.mark.parametrize(
    "fault, detail",
    [
        (("ppt/slides/slide2.xml", b">Appendix<", b">Appendix <"), "text slide 2 shape 2"),
        (("ppt/slides/slide2.xml", b">Appendix<", b">Appendix\n<"), "text slide 2 shape 2"),
        (("ppt/slides/slide2.xml", b"<a:t>Appendix<", b"<a:t> <"), "text slide 2 shape 2"),
        (
            ("ppt/slides/_rels/slide2.xml.rels", b"slideLayout7.xml", b"slideLayout6.xml"),
            "slide2.xml.rels",
        ),
        (
            ("[Content_Types].xml", b'Extension="xml" ContentType="application/xml"', b""),
            "[Content_Types].xml",
        ),
        (
            (
                "[Content_Types].xml",
                b"</Types>",
                b'<Default Extension="exe" ContentType="a/b"/></Types>',
            ),
            "[Content_Types].xml",
        ),
    ],
)
def test_a_real_side_change_is_still_refused_in_another_programs_file(
    deck: Path, monkeypatch: pytest.MonkeyPatch, fault: tuple[str, bytes, bytes], detail: str
) -> None:
    for habit in _WRITER_HABITS.values():
        habit(deck)
    original = deck.read_bytes()
    with monkeypatch.context() as patch:
        _change_member(patch, *fault)
        with pytest.raises(ValueError, match=re.escape(detail)):
            _rename(deck)
    assert deck.read_bytes() == original


def test_a_folder_entry_that_holds_bytes_is_not_ignored(deck: Path) -> None:
    before = deck.read_bytes()
    with ZipFile(deck, "a") as package:
        package.writestr("ppt/hidden/", b"payload")
    assert verification.compare(before, deck.read_bytes()).collateral == ["ppt/hidden/"]


def test_a_space_in_custom_xml_counts(deck: Path) -> None:
    def note(space: str) -> bytes:
        copy = BytesIO(deck.read_bytes())
        with ZipFile(copy, "a") as package:
            package.writestr("customXml/item1.xml", f"<p><b>net</b>{space}<i>sales</i></p>")
        return copy.getvalue()

    assert verification.compare(note(" "), note("")).collateral == ["customXml/item1.xml"]

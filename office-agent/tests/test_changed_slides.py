"""The slides an edit changed come back as one picture with the preview."""

import base64
import json
from collections.abc import Iterator
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from zipfile import ZipFile

import httpx
import pytest
from langchain_core.messages import ToolMessage
from lxml import etree
from PIL import Image
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.opc.package import Part
from pptx.opc.packuri import PackURI
from pptx.oxml import parse_xml
from pptx.oxml.ns import nsdecls
from pptx.util import Inches

from coscribe.runtime_lg.messages import pictures_as_user_message, tool_result_value
from coscribe.runtime_lg.picture_sight import UNASKED_PICTURE, sees_pictures
from coscribe.tools import WorkspaceScope, _thumbnail, build_file_tools, build_presentation_tools
from coscribe.tools._changed_slides import began_as, changed_slides, deck_look, were_shown
from coscribe.tools._read_every_format import PreviewHandles
from coscribe.tools._revisions import checks_for_turn
from coscribe.tools.office.pptx.toolkit import PresentationToolkit


def _deck(path: Path, slides: int = 4) -> bytes:
    deck = Presentation()
    for number in range(1, slides + 1):
        deck.slides.add_slide(deck.slide_layouts[5]).shapes.title.text = f"Title {number}"
    deck.save(str(path))
    return path.read_bytes()


def _retitle(path: Path, *numbers: int) -> None:
    deck = Presentation(str(path))
    for number in numbers:
        deck.slides[number - 1].shapes.title.text += " new"
    deck.save(str(path))


def test_only_the_slides_an_edit_changed_count_and_only_until_shown(tmp_path: Path) -> None:
    path = tmp_path / "d.pptx"
    before = _deck(path)
    with checks_for_turn():
        assert changed_slides(path) == []
        began_as(path, before)
        assert changed_slides(path) == []
        _retitle(path, 2, 4)
        began_as(path, path.read_bytes())
        assert changed_slides(path) == [2, 4]
        look = deck_look(path)
        assert look is not None and were_shown(path, [2], look)
        assert changed_slides(path) == [4]
        _retitle(path, 2)
        assert changed_slides(path) == [2, 4]
    assert changed_slides(path) == []


def test_a_moved_slide_is_not_a_changed_one_and_notes_are_not_drawn(tmp_path: Path) -> None:
    path = tmp_path / "d.pptx"
    before = _deck(path)
    with checks_for_turn():
        began_as(path, before)
        deck = Presentation(str(path))
        order = deck.slides._sldIdLst
        order.insert(0, order[3])
        deck.slides[1].notes_slide.notes_text_frame.text = "Say hello"
        deck.slides.add_slide(deck.slide_layouts[6])
        deck.save(str(path))
        assert changed_slides(path) == [5]


def test_a_change_of_the_master_shows_on_every_slide(tmp_path: Path) -> None:
    path = tmp_path / "d.pptx"
    before = _deck(path)
    with checks_for_turn():
        began_as(path, before)
        deck = Presentation(str(path))
        deck.slide_master.shapes[0].left = 0
        deck.save(str(path))
        assert changed_slides(path) == [1, 2, 3, 4]


def test_a_damaged_deck_has_no_list(tmp_path: Path) -> None:
    path = tmp_path / "d.pptx"
    before = _deck(path)
    with checks_for_turn():
        began_as(path, before)
        path.write_bytes(before[:500])
        assert changed_slides(path) == []
        with ZipFile(path, "w") as package:
            package.writestr("ppt/presentation.xml", "<p>")
        assert changed_slides(path) == []


@pytest.fixture
def drawn(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[list[int]]:
    """No office program: each page a plain picture. Lists how many pages were asked for."""
    asked: list[int] = []

    def previews(path: Path, state: Path, max_pages: int = 8, layout: Any = None) -> Any:
        asked.append(max_pages)
        folder = state / "previews"
        folder.mkdir(parents=True, exist_ok=True)
        count = min(max_pages, len(Presentation(str(path)).slides))
        png = BytesIO()
        Image.new("RGB", (1333, 750), "white").save(png, format="PNG")
        names = [_thumbnail._publish(state, png.getvalue(), {path.resolve()}) for _ in range(count)]
        return names, None

    monkeypatch.setattr(_thumbnail, "render_all_page_previews", previews)
    with WorkspaceScope.track_extra_folders(
        [], preview_owner=("chat", lambda: WorkspaceScope(tmp_path))
    ):
        yield asked


def _look(tmp_path: Path, name: str = "d.pptx") -> Any:
    kit = PresentationToolkit(tmp_path, state_dir=tmp_path / "state")
    return PreviewHandles().bind(kit.render_pptx_preview)(name)


def _forward(result: Any, model: Any = None) -> list[Any]:
    if model is None:
        model = _model("Other", "vision", profile={"image_inputs": True})
    messages, _ = pictures_as_user_message([ToolMessage(result, tool_call_id="1")], model)
    return messages


def _size(result: Any) -> tuple[int, int]:
    url = result[1]["image_url"]["url"]
    with Image.open(BytesIO(base64.b64decode(url.split(",", 1)[1]))) as picture:
        return picture.size


@pytest.mark.parametrize("value", ["ordinary text", ["ordinary content"], None, {"plain": 1}])
def test_bound_tool_keeps_results_without_preview_handles(value: Any) -> None:
    def read(path: str, *, start: int = 1) -> Any:
        """Read ordinary content."""
        assert path == "d.pptx" and start == 2
        return value

    bound = PreviewHandles().bind(read)
    assert bound.__name__ == read.__name__ and bound.__doc__ == read.__doc__
    assert bound("d.pptx", start=2) is value


@pytest.mark.parametrize("unavailable", [False, True])
def test_bound_tool_keeps_ordinary_handles_and_unverified_notice(unavailable: bool) -> None:
    handles = PreviewHandles()
    values: dict[str, Any] = {
        "preview_paths": ["slide.png"],
        "contact_sheets": ["sheet.png"],
        "path": "d.pptx",
    }
    if unavailable:
        values["picture"] = "Changed slides were not visually verified by this model."
    result = handles.bind(lambda: dict(values))()
    assert result == {
        **values,
        "previews": [{"type": "preview", "handle": "sheet.png", "tool": "ViewImage"}],
    }
    for name in ("slide.png", "sheet.png"):
        assert (
            handles.missing(name)
            == f'This is a preview handle. Use ViewImage(path="{name}") to see it.'
        )


@pytest.mark.parametrize("has_handles", [False, True])
def test_bound_picture_keeps_receipt_and_text_metadata(has_handles: bool) -> None:
    handles = PreviewHandles()
    url = "data:image/png;base64,AA=="
    receipt = "opaque-visual-receipt"
    values: dict[str, Any] = {
        "path": "中文.pptx",
        "picture": "Below, as they look now.",
        "pictures": 1,
        "next": "Review the edit",
    }
    if has_handles:
        values.update(preview_paths=["slide.png"], contact_sheets=["sheet.png"])
    # Only the internal image marker and the now-redundant model-facing previews are stripped.
    raw = {**values, _thumbnail.LOOK: (url, receipt)}
    result = handles.bind(lambda: raw)()
    assert result == [
        {"type": "text", "text": json.dumps(values, ensure_ascii=False)},
        {"type": "image_url", "image_url": {"url": url}, UNASKED_PICTURE: receipt},
    ]
    assert "中文.pptx" in result[0]["text"]
    assert raw == values
    if has_handles:
        for name in ("slide.png", "sheet.png"):
            assert (
                handles.missing(name)
                == f'This is a preview handle. Use ViewImage(path="{name}") to see it.'
            )


def test_the_preview_after_an_edit_brings_the_picture(tmp_path: Path, drawn: list[int]) -> None:
    path = tmp_path / "d.pptx"
    before = _deck(path, 12)
    with checks_for_turn():
        assert isinstance(_look(tmp_path), dict)
        began_as(path, before)
        _retitle(path, 2, 11)
        result = _look(tmp_path)
        said = tool_result_value(result)
        assert "(2, 11)" in said["picture"] and said["pictures"] == 1
        assert isinstance(result[1][UNASKED_PICTURE], str)
        assert "previews" not in said and "_look" not in said and "drawn" not in said
        # Slide 11 was drawn for the picture; the rest of the result keeps its eight slides.
        assert drawn[-1] == 11 and len(said["preview_paths"]) == 8
        assert 1500 < _size(result)[0] <= 1568
        assert changed_slides(path) == [2, 11]
        _forward(result)
        assert isinstance(_look(tmp_path), dict)
        _retitle(path, 3)
        assert "(3)" in tool_result_value(_look(tmp_path))["picture"]


def test_more_slides_than_fit_are_named_and_come_next(tmp_path: Path, drawn: list[int]) -> None:
    path = tmp_path / "d.pptx"
    before = _deck(path, 12)
    with checks_for_turn():
        began_as(path, before)
        _retitle(path, *range(1, 13))
        first = _look(tmp_path)
        assert "Changed too: 10, 11, 12;" in tool_result_value(first)["picture"]
        assert _size(first)[0] <= 1568
        _forward(first)
        last = _look(tmp_path)
        assert "(10, 11, 12)" in tool_result_value(last)["picture"]
        _forward(last)
        assert changed_slides(path) == []


def _model(kind: str, name: str, **more: Any) -> Any:
    return type(kind, (SimpleNamespace,), {})(model_name=name, **more)


@pytest.mark.parametrize(
    ("model", "sees"),
    [
        (_model("ChatOpenAI", "gpt-5.4"), True),
        (_model("ChatOpenAI", "gpt-5.4", openai_api_base="http://localhost:11434/v1"), False),
        (_model("ChatOpenAI", "glm-4.6", openai_api_base="https://opencode.ai/zen/v1"), False),
        (_model("Other", "x", profile={"image_inputs": True}), True),
        (_model("Other", "x"), False),
        (None, False),
    ],
)
def test_only_a_model_known_to_read_pictures_gets_one_unasked(model: Any, sees: bool) -> None:
    assert sees_pictures(model) is sees
    picture = {"type": "image_url", "image_url": {"url": "data:image/png;base64,AA=="}}
    text = {"type": "text", "text": json.dumps({"path": "d.pptx"})}
    message = ToolMessage([text, {**picture, UNASKED_PICTURE: True}], tool_call_id="1")
    asked = ToolMessage([text, picture], tool_call_id="2")
    sent, _ = pictures_as_user_message([message, asked], model)
    assert UNASKED_PICTURE not in str(sent) and UNASKED_PICTURE in str(message.content)
    pictures = [b for b in sent[-1].content if b["type"] == "image_url"]
    assert len(pictures) == (2 if sees else 1)


def _registered_preview(root: Path) -> Any:
    tools = build_file_tools(
        root, office_tools=build_presentation_tools(root, state_dir=root / "state")
    )
    return next(tool for tool in tools if tool.__name__ == "PreviewSlides")


def test_hidden_page_mismatch_does_not_issue_or_consume_a_picture(
    tmp_path: Path, drawn: list[int], monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "d.pptx"
    _deck(path, 12)
    deck = Presentation(str(path))
    deck.slides[1]._element.set("show", "0")
    deck.save(str(path))
    renderer = _thumbnail.render_all_page_previews

    def omitting_hidden(*args: Any, **kwargs: Any) -> Any:
        names, reason = renderer(*args, **kwargs)
        return names[:1] + names[2:], reason

    monkeypatch.setattr(_thumbnail, "render_all_page_previews", omitting_hidden)
    with checks_for_turn():
        began_as(path, path.read_bytes())
        _retitle(path, 2, 12)
        result = _registered_preview(tmp_path)("d.pptx")
        assert isinstance(result, dict)
        assert "not" in result["picture"].lower()
        assert changed_slides(path) == [2, 12]


def test_edit_during_render_does_not_mark_new_revision_shown(
    tmp_path: Path, drawn: list[int], monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "d.pptx"
    before = _deck(path)
    renderer = _thumbnail.render_all_page_previews

    def editing_during_render(*args: Any, **kwargs: Any) -> Any:
        result = renderer(*args, **kwargs)
        _retitle(path, 2)
        return result

    monkeypatch.setattr(_thumbnail, "render_all_page_previews", editing_during_render)
    with checks_for_turn():
        began_as(path, before)
        _retitle(path, 2)
        result = _registered_preview(tmp_path)("d.pptx")
        assert isinstance(result, dict)
        assert "not" in result["picture"].lower()
        assert changed_slides(path) == [2]


def test_text_only_model_gets_truthful_notice_without_receipt_or_repeat(
    tmp_path: Path, drawn: list[int]
) -> None:
    path = tmp_path / "d.pptx"
    before = _deck(path, 12)
    with checks_for_turn():
        began_as(path, before)
        _retitle(path, *range(1, 13))
        preview = _registered_preview(tmp_path)
        result = preview("d.pptx")
        assert changed_slides(path) == list(range(1, 13))
        sent, _ = pictures_as_user_message([ToolMessage(result, tool_call_id="1")], None)
        text = str(sent)
        assert "Below, as they look now" not in text and "They need no ViewImage" not in text
        assert "not visually verified" in text.lower() and "image_url" not in text
        assert changed_slides(path) == list(range(1, 13))
        again = preview("d.pptx")
        assert isinstance(again, dict) and "not visually verified" in again["picture"].lower()
        # A model switch can still see the previously refused, current picture, and its remainder.
        sent = _forward(result)
        assert "image_url" in str(sent) and "not visually verified" not in str(sent)
        assert changed_slides(path) == [10, 11, 12]
        last = preview("d.pptx")
        assert "(10, 11, 12)" in tool_result_value(last)["picture"]
        _forward(last)
        assert changed_slides(path) == []


def test_slide_canvas_change_counts_even_without_slide_part_changes(tmp_path: Path) -> None:
    path = tmp_path / "d.pptx"
    before = _deck(path)
    with checks_for_turn():
        began_as(path, before)
        deck = Presentation(str(path))
        deck.slide_width = Inches(13.333)
        deck.save(str(path))
        assert changed_slides(path) == [1, 2, 3, 4]


def test_comments_and_unused_namespaces_do_not_change_text_defaults(tmp_path: Path) -> None:
    path = tmp_path / "d.pptx"
    before = _deck(path)
    with checks_for_turn():
        began_as(path, before)
        deck = Presentation(str(path))
        [defaults] = deck.element.xpath("./p:defaultTextStyle")
        defaults.append(etree.Comment("Copied from the template"))
        etree.cleanup_namespaces(
            deck.element, top_nsmap={"unused": "urn:unused"}, keep_ns_prefixes=["unused"]
        )
        deck.save(str(path))
        assert changed_slides(path) == []


def test_preview_shows_text_inheriting_a_changed_deck_default(
    tmp_path: Path, drawn: list[int]
) -> None:
    path = tmp_path / "d.pptx"
    deck = Presentation()
    first = deck.slides.add_slide(deck.slide_layouts[6])
    first.shapes.add_textbox(0, 0, Inches(3), Inches(1)).text = "Heading"
    second = deck.slides.add_slide(deck.slide_layouts[6])
    table = second.shapes.add_table(1, 1, 0, 0, Inches(3), Inches(1)).table
    table.cell(0, 0).text = "Amount"
    deck.save(str(path))
    with checks_for_turn():
        began_as(path, path.read_bytes())
        preview = _registered_preview(tmp_path)
        assert isinstance(preview("d.pptx"), dict)
        [style] = deck.element.xpath("./p:defaultTextStyle/a:lvl1pPr/a:defRPr")
        style.set("b", "1")
        deck.save(str(path))
        result = preview("d.pptx")
        assert isinstance(result, list)
        assert "(1, 2)" in tool_result_value(result)["picture"]
        assert changed_slides(path) == [1, 2]
        assert "image_url" in str(_forward(result))
        assert changed_slides(path) == []
        assert isinstance(preview("d.pptx"), dict)


def test_preview_follows_the_imported_tables_custom_style(tmp_path: Path, drawn: list[int]) -> None:
    path = tmp_path / "d.pptx"
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    table = slide.shapes.add_table(2, 2, Inches(1), Inches(1), Inches(7), Inches(4)).table
    table.first_row = table.horz_banding = False
    table.cell(0, 0).text = "Revenue"
    style_id = "{BDE58DCB-106A-4BBD-A3E3-C311610E64A1}"
    table._tbl.xpath("./a:tblPr/a:tableStyleId")[0].text = style_id
    styles = deck.part.part_related_by(RT.TABLE_STYLES)
    styles.partname = PackURI("/ppt/custom/tablePalette.xml")
    styles.blob = (
        f'<a:tblStyleLst {nsdecls("a")} def="{style_id}">'
        f'<a:tblStyle styleId="{style_id}" styleName="Custom"><a:wholeTbl><a:tcStyle>'
        '<a:fill><a:solidFill><a:srgbClr val="CC3333"/></a:solidFill></a:fill>'
        '</a:tcStyle></a:wholeTbl></a:tblStyle></a:tblStyleLst>'
    ).encode()
    deck.save(str(path))
    with checks_for_turn():
        began_as(path, path.read_bytes())
        preview = _registered_preview(tmp_path)
        deck = Presentation(str(path))
        styles = deck.part.part_related_by(RT.TABLE_STYLES)
        styles.blob = styles.blob.replace(b"CC3333", b"33CC33")
        deck.save(str(path))
        result = preview("d.pptx")
        assert isinstance(result, list) and "(1)" in tool_result_value(result)["picture"]
        assert changed_slides(path) == [1]
        assert "image_url" in str(_forward(result))
        assert isinstance(preview("d.pptx"), dict) and changed_slides(path) == []

        deck.core_properties.title = "Reviewed"
        deck.element.set("saveSubsetFonts", "0")
        view = deck.part.part_related_by(RT.VIEW_PROPS)
        view.blob = view.blob.replace(b"sldThumbnailView", b"slideView")
        xml = etree.fromstring(styles.blob)
        xml.append(etree.Comment("Imported"))
        styles.blob = etree.tostring(xml, pretty_print=True)
        deck.save(str(path))
        assert isinstance(preview("d.pptx"), dict) and changed_slides(path) == []


def test_section_metadata_does_not_mask_changes_to_real_slides(tmp_path: Path) -> None:
    path = tmp_path / "d.pptx"
    before = _deck(path, 1)
    deck = Presentation(str(path))
    sections = parse_xml(
        f'<p:extLst {nsdecls("p")} xmlns:p14="http://schemas.microsoft.com/office/powerpoint/2010/main">'
        '<p:ext uri="{521415D9-36F7-43E2-AB2F-B90AF26B5E84}"><p14:sectionLst>'
        '<p14:section name="Intro" id="{BDE58DCB-106A-4BBD-A3E3-C311610E64A1}">'
        f'<p14:sldIdLst><p14:sldId id="{deck.slides[0].slide_id}"/></p14:sldIdLst>'
        '</p14:section></p14:sectionLst></p:ext></p:extLst>'
    )
    with checks_for_turn():
        began_as(path, before)
        deck.element.append(sections)
        deck.save(str(path))
        assert deck_look(path) is not None and changed_slides(path) == []
        _retitle(path, 1)
        assert changed_slides(path) == [1]


@pytest.mark.parametrize("data", [b"<broken", b'<a:styles xmlns:a="relative"/>'])
def test_noncanonical_table_styles_still_count_as_changes(tmp_path: Path, data: bytes) -> None:
    path = tmp_path / "d.pptx"
    before = _deck(path, 1)
    deck = Presentation(str(path))
    with checks_for_turn():
        began_as(path, before)
        deck.part.part_related_by(RT.TABLE_STYLES).blob = data
        deck.save(str(path))
        assert changed_slides(path) == [1]


@pytest.mark.parametrize("change", ["theme", "font data", "font mapping"])
def test_presentation_theme_and_embedded_fonts_are_shared(tmp_path: Path, change: str) -> None:
    path = tmp_path / "d.pptx"
    _deck(path, 2)
    deck = Presentation(str(path))
    # A master normally points to the same theme, which would mask a missed presentation link.
    theme = deck.part.part_related_by(RT.THEME)
    separate = Part(
        PackURI("/ppt/theme/deck.xml"), theme.content_type, deck.part.package, theme.blob
    )
    deck.part.drop_rel(deck.part.rels.get_or_add(RT.THEME, theme))
    deck.part.relate_to(separate, RT.THEME)
    font = Part(
        PackURI("/ppt/fonts/body.fntdata"), "application/x-fontdata", deck.part.package, b"A"
    )
    rel = deck.part.relate_to(font, RT.FONT)
    fonts = parse_xml(
        f'<p:embeddedFontLst {nsdecls("p", "r")}><p:embeddedFont>'
        f'<p:font typeface="Example"/><p:regular r:id="{rel}"/>'
        '</p:embeddedFont></p:embeddedFontLst>'
    )
    deck.element.insert_element_before(fonts, "p:defaultTextStyle")
    deck.save(str(path))
    with checks_for_turn():
        began_as(path, path.read_bytes())
        if change == "theme":
            separate.blob = theme.blob.replace(b"4F81BD", b"345678")
        elif change == "font data":
            font.blob = b"B"
        else:
            fonts[0][0].set("typeface", "Replacement")
        deck.save(str(path))
        assert changed_slides(path) == [1, 2]


@pytest.mark.parametrize(
    "setting", ["firstSlideNum", "strictFirstAndLastChars", "showSpecialPlsOnTitleSld", "kinsoku"]
)
def test_deck_settings_that_can_change_visible_text(tmp_path: Path, setting: str) -> None:
    path = tmp_path / "d.pptx"
    before = _deck(path, 2)
    deck = Presentation(str(path))
    with checks_for_turn():
        began_as(path, before)
        if setting == "kinsoku":
            rules = parse_xml(
                f'<p:kinsoku {nsdecls("p")} lang="ja-JP" invalStChars="。" invalEndChars="「"/>'
            )
            deck.element.insert_element_before(rules, "p:defaultTextStyle")
        else:
            deck.element.set(setting, "12" if setting == "firstSlideNum" else "0")
        deck.save(str(path))
        assert changed_slides(path) == [1, 2]


@pytest.mark.parametrize("name", ["gpt-4o", "gpt-5.4"])
def test_custom_openai_alias_is_not_proof_of_image_input(name: str) -> None:
    from langchain_openai import ChatOpenAI

    def refuse(request: httpx.Request) -> httpx.Response:
        raise AssertionError(f"Unexpected provider request: {request.url}")

    with httpx.Client(transport=httpx.MockTransport(refuse)) as client:
        custom = ChatOpenAI(
            model=name, api_key="stub-only", base_url="http://127.0.0.1:11434/v1",
            http_client=client, max_retries=0,
        )
        official = ChatOpenAI(
            model=name, api_key="stub-only", base_url="https://api.openai.com/v1",
            http_client=client, max_retries=0,
        )
        assert not sees_pictures(custom)
        assert sees_pictures(official)
        text = {"type": "text", "text": json.dumps({"picture": "Below, as they look now."})}
        image = {"type": "image_url", "image_url": {"url": "data:image/png;base64,AA=="}}
        result = [text, {**image, UNASKED_PICTURE: True}]
        assert "image_url" not in str(_forward(result, custom))
        assert "Below, as they look now" not in str(_forward(result, custom))
        assert "image_url" in str(_forward(result, official))


def test_deck_changed_between_tool_result_and_model_request_stays_pending(
    tmp_path: Path, drawn: list[int]
) -> None:
    path = tmp_path / "d.pptx"
    before = _deck(path)
    with checks_for_turn():
        began_as(path, before)
        _retitle(path, 2)
        preview = _registered_preview(tmp_path)
        old = preview("d.pptx")
        _retitle(path, 2)
        sent = _forward(old)
        assert "image_url" not in str(sent) and "not visually verified" in str(sent)
        assert changed_slides(path) == [2]
        current = preview("d.pptx")
        assert "image_url" in str(_forward(current))
        assert changed_slides(path) == []
        _retitle(path, 2)
        assert "image_url" not in str(_forward(current))
        assert changed_slides(path) == [2]


def test_a_hidden_prefix_cannot_be_matched_by_a_full_truncated_preview(
    tmp_path: Path, drawn: list[int]
) -> None:
    path = tmp_path / "d.pptx"
    _deck(path, 12)
    deck = Presentation(str(path))
    deck.slides[1]._element.set("show", "0")
    deck.save(str(path))
    with checks_for_turn():
        began_as(path, path.read_bytes())
        _retitle(path, 3)
        result = _registered_preview(tmp_path)("d.pptx")
        # The renderer returned eight pages but may have skipped a hidden slide within those eight.
        assert isinstance(result, dict) and "could not be matched" in result["picture"]
        assert changed_slides(path) == [3]


def test_layout_chart_and_picture_dependencies_are_local(tmp_path: Path) -> None:
    path = tmp_path / "d.pptx"
    image = tmp_path / "picture.png"
    Image.new("RGB", (20, 20), "red").save(image)
    deck = Presentation()
    for layout in (5, 5, 6, 6):
        deck.slides.add_slide(deck.slide_layouts[layout])
    data = CategoryChartData()
    data.categories = ["A", "B"]
    data.add_series("Series", (1, 2))
    deck.slides[2].shapes.add_chart(
        XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(1), Inches(1), Inches(3), Inches(2), data
    )
    deck.slides[3].shapes.add_picture(str(image), Inches(1), Inches(1))
    deck.save(str(path))
    with checks_for_turn():
        began_as(path, path.read_bytes())
        deck = Presentation(str(path))
        deck.slide_layouts[5].shapes[0].left += Inches(0.1)
        deck.save(str(path))
        assert changed_slides(path) == [1, 2]
        look = deck_look(path)
        assert look is not None and were_shown(path, [1, 2], look)
        deck = Presentation(str(path))
        data = CategoryChartData()
        data.categories = ["A", "B"]
        data.add_series("Series", (5, 6))
        deck.slides[2].shapes[0].chart.replace_data(data)
        deck.save(str(path))
        assert changed_slides(path) == [3]
        look = deck_look(path)
        assert look is not None and were_shown(path, [3], look)
        Image.new("RGB", (20, 20), "blue").save(image)
        with ZipFile(path) as package:
            parts = {name: package.read(name) for name in package.namelist()}
        media = next(name for name in parts if name.startswith("ppt/media/"))
        parts[media] = image.read_bytes()
        with ZipFile(path, "w") as package:
            for name, value in parts.items():
                package.writestr(name, value)
        assert changed_slides(path) == [4]

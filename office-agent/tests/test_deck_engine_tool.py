"""`BuildPresentation`, the deck engine's tool, and the instructions that send new decks to it.

The tool's description is the page contract the model writes to, so a page using everything it
allows must compile without an error; the rest pins the tool's path rules and its refusal.
"""

from __future__ import annotations

import zipfile
from pathlib import Path
from typing import Any

import pytest
from lxml import etree
from PIL import Image
from pptx import Presentation

from coscribe.tools import NEW_DECK_INSTRUCTIONS
from coscribe.tools.office.pptx.engine.tool import build_engine_tools
from coscribe.tools.presentations import build_presentation_tools
from coscribe.tools.skills import load_builtin_skills

_SVG = (
    'xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 720" font-family="Microsoft YaHei, Arial"'
)

# One of everything the tool's description allows.
EVERYTHING = f"""<svg {_SVG}>
  <defs>
    <linearGradient id="band" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#1A73E8"/><stop offset="100%" stop-color="#0D47A1"/>
    </linearGradient>
    <radialGradient id="glow" cx="0.5" cy="0.5" r="0.5">
      <stop offset="0%" stop-color="#FFFFFF" stop-opacity="0.4"/>
      <stop offset="100%" stop-color="#FFFFFF" stop-opacity="0"/>
    </radialGradient>
    <filter id="soft" x="-15%" y="-20%" width="130%" height="150%">
      <feDropShadow dx="0" dy="6" stdDeviation="8" flood-color="#000000" flood-opacity="0.10"/>
    </filter>
    <clipPath id="round"><circle cx="1100" cy="560" r="80"/></clipPath>
    <marker id="arrow" markerWidth="10" markerHeight="10" refX="9" refY="5" orient="auto">
      <path d="M0,0 L10,5 L0,10 Z" fill="#5B6B7B"/>
    </marker>
  </defs>
  <rect x="0" y="0" width="1280" height="720" fill="#F7F9FC"/>
  <text id="title" x="64" y="90" font-size="40" font-weight="bold"
    fill="#1E2A36">一页全部元素</text>
  <rect x="64" y="120" width="1152" height="8" fill="url(#band)"/>
  <g id="card" transform="translate(64 160)">
    <rect x="0" y="0" width="360" height="200" rx="12" fill="#FFFFFF" filter="url(#soft)"/>
    <text x="24" y="60" font-size="20" fill="#5B6B7B">华东 <tspan font-weight="bold"
      fill="#1A73E8">+12.2%</tspan><tspan x="24" dy="30">第二行</tspan></text>
  </g>
  <circle cx="600" cy="260" r="40" fill="#1A73E8" fill-opacity="0.12"/>
  <ellipse cx="760" cy="260" rx="60" ry="30" fill="url(#glow)" stroke="#1A73E8"/>
  <line x1="480" y1="400" x2="900" y2="400" stroke="#5B6B7B" stroke-width="2"
    marker-end="url(#arrow)"/>
  <polyline points="480,500 560,460 640,480 720,430" fill="none" stroke="#0D47A1"
    stroke-opacity="0.8" stroke-width="3"/>
  <polygon points="980,200 1040,300 920,300" fill="#F2A541" opacity="0.9"/>
  <path d="M 64 600 C 200 540 300 660 440 600 Q 520 560 600 600 Z" fill="#E8F0FE"/>
  <image href="../photo.png" x="1020" y="480" width="160" height="160" clip-path="url(#round)"/>
</svg>"""


def _tool(workspace: Path, **kwargs: Any) -> Any:
    (tool,) = build_engine_tools(workspace, **kwargs)
    return tool


def _write(folder: Path, name: str, svg: str) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text(svg, encoding="utf-8")


def _title_page(title: str) -> str:
    title_text = f'<text id="title" x="64" y="90" font-size="40" fill="#1E2A36">{title}</text>'
    return f"<svg {_SVG}>{title_text}</svg>"


def test_a_page_using_everything_the_contract_allows_compiles_cleanly(tmp_path: Path) -> None:
    Image.new("RGB", (160, 160), "#C00000").save(tmp_path / "photo.png")
    _write(tmp_path / "deck-pages", "01-all.svg", EVERYTHING)

    result = _tool(tmp_path)("deck-pages", "deck.pptx")

    assert result["ok"], result
    assert "errors" not in result["pages"][0]
    assert result["path"] == "deck.pptx"
    assert "no ReviewWork" in result["next"]
    slide = Presentation(str(tmp_path / "deck.pptx")).slides[0]
    assert slide.shapes.title.text == "一页全部元素"
    assert "card" in {shape.name for shape in slide.shapes}


def test_an_element_id_names_its_shape_for_the_edit_tools(tmp_path: Path) -> None:
    _write(
        tmp_path / "deck-pages",
        "01.svg",
        f'<svg {_SVG}><text id="title" x="64" y="100" font-size="40">发布</text>'
        '<text id="price" x="64" y="300" font-size="40">399 元</text></svg>',
    )
    _tool(tmp_path)("deck-pages", "deck.pptx")
    edit = {t.__name__: t for t in build_presentation_tools(tmp_path)}["EditShape"]  # type: ignore[attr-defined]

    edit(path="deck.pptx", slide=1, shape_index="price", text_color="C2410C")

    shapes = {s.name: s for s in Presentation(str(tmp_path / "deck.pptx")).slides[0].shapes}
    run = shapes["price"].text_frame.paragraphs[0].runs[0]
    assert str(run.font.color.rgb) == "C2410C"


def test_sources_feed_the_number_check(tmp_path: Path) -> None:
    _write(
        tmp_path / "pages",
        "1.svg",
        f'<svg {_SVG}><text id="title" x="64" y="90" font-size="40" fill="#1E2A36">'
        "营收 5,410 与 9,999</text></svg>",
    )
    (tmp_path / "notes.md").write_text("华东 5410 万元", encoding="utf-8")

    result = _tool(tmp_path)("pages", "deck.pptx", sources=["notes.md"])

    (warning,) = result["pages"][0]["warnings"]
    assert "9999" in warning and "5410" not in warning


@pytest.mark.parametrize(
    ("pages_dir", "path", "sources", "message"),
    [
        ("missing", "deck.pptx", None, "Not a folder"),
        ("pages", "deck.ppt", None, "must end in .pptx"),
        ("pages", "deck.pptx", ["nowhere.docx"], "does not exist"),
    ],
)
def test_bad_arguments_are_refused_before_anything_is_written(
    tmp_path: Path, pages_dir: str, path: str, sources: list[str] | None, message: str
) -> None:
    _write(tmp_path / "pages", "1.svg", _title_page("一"))

    with pytest.raises(ValueError, match=message):
        _tool(tmp_path)(pages_dir, path, sources=sources)
    assert not (tmp_path / "deck.pptx").exists()


def test_pages_or_a_deck_outside_the_workspace_are_refused(tmp_path: Path) -> None:
    workspace = tmp_path / "work"
    _write(tmp_path / "elsewhere", "1.svg", _title_page("一"))
    _write(workspace / "pages", "1.svg", _title_page("一"))
    tool = _tool(workspace)

    with pytest.raises(PermissionError):
        tool(str(tmp_path / "elsewhere"), "deck.pptx")
    with pytest.raises(PermissionError):
        tool("pages", str(tmp_path / "deck.pptx"))


def test_pages_in_a_trusted_folder_take_images_from_that_folder(tmp_path: Path) -> None:
    trusted = tmp_path / "trusted"
    trusted.mkdir()
    Image.new("RGB", (40, 20), "#C00000").save(trusted / "photo.png")
    _write(
        trusted / "pages",
        "1.svg",
        f'<svg {_SVG}><image href="../photo.png" x="10" y="200" width="400" height="200"/></svg>',
    )

    result = _tool(tmp_path / "work", extra_writable=[trusted])(
        str(trusted / "pages"), str(trusted / "deck.pptx")
    )

    assert result["ok"], result


def test_revisions_update_one_deck_and_an_explicit_copy_has_its_own_pages(tmp_path: Path) -> None:
    tool = _tool(tmp_path)
    for title in ("第一稿", "第二稿", "第三稿"):
        _write(tmp_path / "pages", "1.svg", _title_page(title))
        assert tool("pages", "deck.pptx")["ok"]
        assert list(tmp_path.glob("*.pptx")) == [tmp_path / "deck.pptx"]
        assert Presentation(str(tmp_path / "deck.pptx")).slides[0].shapes.title.text == title

    _write(tmp_path / "copy-pages", "1.svg", _title_page("另一个版本"))
    assert tool("copy-pages", "copy.pptx")["ok"]
    assert Presentation(str(tmp_path / "deck.pptx")).slides[0].shapes.title.text == "第三稿"
    assert Presentation(str(tmp_path / "copy.pptx")).slides[0].shapes.title.text == "另一个版本"


def test_pages_away_from_the_deck_are_refused(tmp_path: Path) -> None:
    _write(tmp_path / "work" / "slides", "1.svg", _title_page("一"))
    with pytest.raises(ValueError, match="same folder as the .pptx"):
        _tool(tmp_path)("work/slides", "deck.pptx")
    assert not (tmp_path / "deck.pptx").exists()
    assert _tool(tmp_path)("work/slides", "work/deck.pptx")["ok"]


def test_a_deck_changed_after_its_build_is_refused_with_the_way_out(tmp_path: Path) -> None:
    _write(tmp_path / "pages", "1.svg", _title_page("一"))
    tool = _tool(tmp_path)
    tool("pages", "deck.pptx")
    prs = Presentation(str(tmp_path / "deck.pptx"))
    prs.slides[0].shapes.title.text = "用户改过"
    prs.save(str(tmp_path / "deck.pptx"))

    with pytest.raises(ValueError, match="edit_pptx_") as conflict:
        tool("pages", "deck.pptx")
    assert "ask the user before using replace_changes" in str(conflict.value)
    assert "Create a separate version only if the user requests one." in str(conflict.value)
    assert list(tmp_path.glob("*.pptx")) == [tmp_path / "deck.pptx"]
    assert Presentation(str(tmp_path / "deck.pptx")).slides[0].shapes.title.text == "用户改过"

    assert tool("pages", "deck.pptx", replace_changes=True)["ok"]


def test_the_instructions_send_new_decks_to_the_skill_and_the_tool_that_exist() -> None:
    (skill,) = [s for s in load_builtin_skills() if "BuildPresentation" in s.description]

    assert f'Skill("{skill.name}")' in NEW_DECK_INSTRUCTIONS
    assert build_engine_tools(Path("."))[0].__name__ in NEW_DECK_INSTRUCTIONS


def test_a_picture_to_redraw_goes_to_the_pages_skill_and_not_to_a_script() -> None:
    # A run drew a flowchart picture with a python-pptx script, unmeasured and with no pages.
    (skill,) = [s for s in load_builtin_skills() if "BuildPresentation" in s.description]
    route = NEW_DECK_INSTRUCTIONS.split("Skill")[0]

    assert "picture" in route and "editable slide" in route
    assert "python-pptx script" in NEW_DECK_INSTRUCTIONS
    assert "redrawing a picture" in skill.description


def test_a_scaled_group_with_text_is_reported_as_the_contract_says(tmp_path: Path) -> None:
    _write(
        tmp_path / "pages",
        "1.svg",
        f'<svg {_SVG}><g id="card" transform="translate(64 160) scale(2)">'
        '<text x="0" y="40" font-size="20" fill="#1E2A36">华东</text></g></svg>',
    )

    result = _tool(tmp_path)("pages", "deck.pptx")

    assert not result["ok"]
    assert any("card" in e for e in result["pages"][0]["errors"])


def test_only_a_build_without_findings_says_no_reviewer_is_needed(tmp_path: Path) -> None:
    _write(tmp_path / "deck-pages", "01.svg", _title_page("出口 2025 年 9999 万辆"))
    (tmp_path / "notes.md").write_text("出口 2025 年", encoding="utf-8")

    result = _tool(tmp_path)("deck-pages", "deck.pptx", sources=["notes.md"])

    assert result["ok"] and "next" not in result, result


def test_a_polygon_that_is_a_diamond_triangle_or_box_becomes_that_shape(tmp_path: Path) -> None:
    from coscribe_pptx.presets import preset_of

    _write(
        tmp_path / "deck-pages",
        "01.svg",
        f"""<svg {_SVG}>
  <polygon id="decision" points="640,200 760,300 640,400 520,300" fill="#E0F2F1"
    stroke="#0F9F9A" stroke-width="3"/>
  <polygon id="up" points="100,500 160,600 40,600" fill="#F2A541"/>
  <polygon id="box" points="900,500 1100,500 1100,600 900,600" fill="#1A73E8"/>
  <polygon id="free" points="900,100 1100,120 1080,300 920,260" fill="#5B6B7B"/>
</svg>""",
    )
    _tool(tmp_path)("deck-pages", "deck.pptx")

    shapes = {s.name: s for s in Presentation(str(tmp_path / "deck.pptx")).slides[0].shapes}
    prst = {name: s._element.xpath(".//a:prstGeom/@prst") for name, s in shapes.items()}
    assert (prst["decision"], prst["up"], prst["box"]) == (["diamond"], ["triangle"], ["rect"])
    assert prst["free"] == [] and shapes["free"]._element.xpath(".//a:custGeom")
    diamond = shapes["decision"]
    assert (diamond.left, diamond.top, diamond.width, diamond.height) == (
        520 * 9525,
        200 * 9525,
        240 * 9525,
        200 * 9525,
    )
    assert preset_of([(0, 0), (10, 5), (0, 10), (-10, 5)]) == "diamond"
    assert preset_of([(0, 0), (10, 3), (0, 10), (-10, 3)]) is None  # a kite stays a freeform


def _star(cx: float, cy: float, outer: float, inner: float) -> str:
    import math

    corners = []
    for i in range(10):
        radius = outer if i % 2 == 0 else inner
        angle = math.radians(-90 + 36 * i)
        corners.append(f"{cx + radius * math.cos(angle):.2f},{cy + radius * math.sin(angle):.2f}")
    return " ".join(corners)


def test_a_drawn_star_or_flat_hexagon_becomes_that_shape_with_its_proportions(
    tmp_path: Path,
) -> None:
    from coscribe_pptx.presets import adjusted_preset_of

    _write(
        tmp_path / "deck-pages",
        "01.svg",
        f"""<svg {_SVG}>
  <polygon id="star" points="{_star(300, 300, 100, 38.2)}" fill="#EBAE46"/>
  <polygon id="hex" points="500,400 530,348 590,348 620,400 590,452 530,452" fill="#2F7F78"/>
  <polygon id="pointy" points="800,300 852,330 852,390 800,420 748,390 748,330" fill="#8A7CB8"/>
</svg>""",
    )
    _tool(tmp_path)("deck-pages", "deck.pptx")

    shapes = {s.name: s for s in Presentation(str(tmp_path / "deck.pptx")).slides[0].shapes}
    assert shapes["star"]._element.xpath(".//a:prstGeom/@prst") == ["star5"]
    # 38.2 / 100 is a regular star's inner radius: PowerPoint's own default proportion.
    (adj,) = shapes["star"]._element.xpath(".//a:gd[@name='adj']/@fmla")
    assert abs(int(adj.split()[1]) - 19098) <= 10
    assert shapes["hex"]._element.xpath(".//a:prstGeom/@prst") == ["hexagon"]
    assert shapes["hex"]._element.xpath(".//a:gd[@name='adj']/@fmla") == ["val 28846"]  # 30/104
    assert shapes["pointy"]._element.xpath(".//a:custGeom")  # point up: not this preset
    assert adjusted_preset_of([(0, 0), (10, 0), (10, 10), (0, 10), (5, 12), (5, -2)]) is None


def test_a_ring_slice_pie_chord_and_arc_become_presets_that_keep_their_angles(
    tmp_path: Path,
) -> None:
    # A ring's quarter from 12 to 3 o'clock, outer radius 100 and inner 60, centre (300, 300).
    ring = "M 300 200 A 100 100 0 0 1 400 300 L 360 300 A 60 60 0 0 0 300 240 Z"
    _write(
        tmp_path / "deck-pages",
        "01.svg",
        f"""<svg {_SVG}>
  <path id="ring" d="{ring}" fill="#2F7F78"/>
  <path id="pie" d="M 600 300 L 700 300 A 100 100 0 0 1 600 400 Z" fill="#EBAE46"/>
  <path id="chord" d="M 900 200 A 100 100 0 0 1 1000 300 Z" fill="#8A7CB8"/>
  <path id="arc" d="M 300 500 A 100 100 0 0 1 300 700" fill="none" stroke="#1E2A36"/>
  <path id="oval" d="M 600 500 A 120 60 0 0 1 720 560 L 600 560 Z" fill="#8A7CB8"/>
</svg>""",
    )
    _tool(tmp_path)("deck-pages", "deck.pptx")

    shapes = {s.name: s for s in Presentation(str(tmp_path / "deck.pptx")).slides[0].shapes}

    def guides(name: str) -> dict[str, str]:
        found = shapes[name]._element.xpath(".//a:gd")
        return {g.get("name"): g.get("fmla") for g in found}

    def box(name: str) -> tuple[int, int, int, int]:
        s = shapes[name]
        return s.left // 9525, s.top // 9525, s.width // 9525, s.height // 9525

    assert shapes["ring"]._element.xpath(".//a:prstGeom/@prst") == ["blockArc"]
    # Clockwise from 270 degrees to 0 in 60000ths; a band 40 thick of radius 100 is 0.2.
    assert guides("ring") == {"adj1": "val 16200000", "adj2": "val 0", "adj3": "val 20000"}
    assert box("ring") == (200, 200, 200, 200)
    assert shapes["pie"]._element.xpath(".//a:prstGeom/@prst") == ["pie"]
    assert guides("pie") == {"adj1": "val 0", "adj2": "val 5400000"}
    assert shapes["chord"]._element.xpath(".//a:prstGeom/@prst") == ["chord"]
    assert shapes["arc"]._element.xpath(".//a:prstGeom/@prst") == ["arc"]
    assert guides("arc") == {"adj1": "val 16200000", "adj2": "val 5400000"}
    assert shapes["oval"]._element.xpath(".//a:custGeom")  # an ellipse's slice stays a freeform


def test_a_run_holds_only_its_text_and_a_space_in_it_stays(tmp_path: Path) -> None:
    _write(
        tmp_path / "deck-pages",
        "01.svg",
        f"""<svg {_SVG}>
  <text id="title" x="640" y="90" font-size="40" text-anchor="middle">客户投诉闭环处理流程</text>
  <text id="gap" x="64" y="300" font-size="20">A <tspan font-weight="bold">B</tspan></text>
</svg>""",
    )
    _tool(tmp_path)("deck-pages", "deck.pptx")

    with zipfile.ZipFile(tmp_path / "deck.pptx") as package:
        slide = etree.fromstring(package.read("ppt/slides/slide1.xml"))
    # Read as a plain XML reader would: python-pptx's run class answers `itertext` itself.
    runs = [
        "".join(run.itertext())
        for run in slide.iter("{http://schemas.openxmlformats.org/drawingml/2006/main}r")
    ]
    assert runs == ["客户投诉闭环处理流程", "A ", "B"]


def test_a_label_written_one_text_per_line_becomes_one_text_box(tmp_path: Path) -> None:
    _write(
        tmp_path / "deck-pages",
        "01.svg",
        f"""<svg {_SVG}>
  <polygon points="640,200 760,300 640,400 520,300" fill="#E0F2F1"/>
  <text id="ask" x="640" y="292" font-size="20" text-anchor="middle">是否重大</text>
  <text x="640" y="318" font-size="20" text-anchor="middle">问题？</text>
  <text x="640" y="360" font-size="14" text-anchor="middle">另一段</text>
  <text x="100" y="600" font-size="20">左</text>
  <text x="900" y="626" font-size="20">右</text>
</svg>""",
    )
    _tool(tmp_path)("deck-pages", "deck.pptx")

    shapes = Presentation(str(tmp_path / "deck.pptx")).slides[0].shapes
    texts = {s.name: s.text_frame.text for s in shapes if s.has_text_frame and s.text_frame.text}
    assert texts["ask"] == "是否重大\n问题？"  # one box, a paragraph a line
    assert sorted(texts.values()) == sorted(["是否重大\n问题？", "另一段", "左", "右"])


def test_an_elbow_drawn_as_one_path_or_polyline_becomes_an_elbow_connector(tmp_path: Path) -> None:
    _write(
        tmp_path / "deck-pages",
        "01.svg",
        f"""<svg {_SVG}>
  <defs><marker id="head" markerWidth="10" markerHeight="10" refX="9" refY="5" orient="auto">
    <path d="M0,0 L10,5 L0,10 Z" fill="#333333"/></marker></defs>
  <path id="down" d="M100 100 H300 V250" fill="none" stroke="#333333" stroke-width="3"
    marker-end="url(#head)"/>
  <path id="back" d="M900,600 L900,400 L600,400 L600,200" fill="none" stroke="#333333"
    stroke-width="3" marker-end="url(#head)"/>
  <polyline id="step" points="700,650 1000,650 1000,700" fill="none" stroke="#333333"/>
  <polyline id="zigzag" points="100,500 200,450 300,520" fill="none" stroke="#333333"/>
</svg>""",
    )
    result = _tool(tmp_path)("deck-pages", "deck.pptx")

    assert result["ok"], result
    with zipfile.ZipFile(tmp_path / "deck.pptx") as package:
        slide = etree.fromstring(package.read("ppt/slides/slide1.xml"))
    a = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
    found = {}
    for shape in slide.iter():
        props = shape.find(".//{*}cNvPr")
        if props is None or shape.tag.split("}")[1] not in ("sp", "cxnSp"):
            continue
        geom = shape.find(f".//{a}prstGeom")
        xfrm = shape.find(f".//{a}xfrm")
        found[props.get("name")] = (
            shape.tag.split("}")[1],
            None if geom is None else geom.get("prst"),
            dict(xfrm.attrib),
            shape.find(f".//{a}tailEnd") is not None,
        )
    assert found["down"] == ("cxnSp", "bentConnector2", {}, True)
    tag, prst, xfrm, arrow = found["back"]
    assert (tag, prst, arrow) == ("cxnSp", "bentConnector3", True)
    assert xfrm.get("rot") in ("5400000", "16200000")
    assert found["step"][:3] == ("cxnSp", "bentConnector2", {})
    assert found["zigzag"][:2] == ("sp", None)  # slanted: stays a freeform


def test_lines_after_a_tspan_set_by_y_or_px_keep_their_place(tmp_path: Path) -> None:
    _write(
        tmp_path / "deck-pages",
        "01.svg",
        f"""<svg {_SVG}>
  <text x="100" y="100" font-size="20"><tspan x="100" y="110">First</tspan></text>
  <text x="100" y="126" font-size="20">Second</text>
  <text x="500" y="100" font-size="20"><tspan x="500" dy="0px">Third</tspan></text>
  <text x="500" y="126" font-size="20">Fourth</text>
</svg>""",
    )
    result = _tool(tmp_path)("deck-pages", "deck.pptx")

    assert result["ok"] is not None
    shapes = Presentation(str(tmp_path / "deck.pptx")).slides[0].shapes
    texts = sorted(s.text_frame.text for s in shapes if s.has_text_frame and s.text_frame.text)
    assert texts == ["First", "Fourth", "Second", "Third"]


def test_text_set_much_smaller_than_the_picture_it_redraws_is_called_out(tmp_path: Path) -> None:
    from PIL import ImageDraw, ImageFont

    picture = Image.new("RGB", (1280, 720), "#FFFFFF")
    draw = ImageDraw.Draw(picture)
    font = ImageFont.load_default(size=40)
    draw.text((200, 300), "Receive and log", fill="#1E2A36", font=font)
    draw.text((700, 300), "Check the cause", fill="#1E2A36", font=font)
    picture.save(tmp_path / "chart.png")
    # The first label at less than half the picture's size, the second at about its size.
    _write(
        tmp_path / "deck-pages",
        "01.svg",
        f"""<svg {_SVG}>
  <text x="200" y="336" font-size="16">Receive and log</text>
  <g transform="translate(700 0)"><text x="0" y="336" font-size="38">Check the cause</text></g>
</svg>""",
    )

    result = _tool(tmp_path)("deck-pages", "deck.pptx", sources=["chart.png"])

    warnings = result["pages"][0].get("warnings", [])
    assert any("'Receive and log' is set at 16 px" in w for w in warnings), warnings
    assert not any("Check the cause" in w for w in warnings)


def test_external_width_is_refused_before_rebuild_preparation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from coscribe.tools.office.pptx.engine import build

    _write(tmp_path / "pages", "1.svg", _title_page("Report"))
    tool = _tool(tmp_path)
    tool("pages", "deck.pptx")
    path = tmp_path / "deck.pptx"
    deck = Presentation(path)
    deck.slide_width = 7315200
    deck.save(path)
    external = path.read_bytes()
    with monkeypatch.context() as patch:
        patch.setattr(build, "page_sources", lambda *_: pytest.fail("prepared a stale build"))
        with pytest.raises(ValueError, match="ask the user before using replace_changes"):
            tool("pages", path.name)
    assert path.read_bytes() == external
    assert Presentation(path).slide_width == 7315200


def test_after_one_look_in_a_request_the_deck_is_delivered(tmp_path: Path) -> None:
    """Without a reviewer the model kept looking, editing and rebuilding on its own."""
    from coscribe.tools import WorkspaceScope
    from coscribe.tools.office.pptx.engine.tool import AFTER_THE_LOOK
    from coscribe.tools.office.pptx.toolkit import PresentationToolkit

    _write(tmp_path / "deck-pages", "01.svg", _title_page("季度回顾"))
    build = _tool(tmp_path)
    preview = PresentationToolkit(tmp_path, state_dir=tmp_path / "state").render_pptx_preview

    with WorkspaceScope.track_extra_folders(
        [], preview_owner=("chat", lambda: WorkspaceScope(tmp_path))
    ):
        assert "no ReviewWork" in build("deck-pages", "deck.pptx")["next"]
        # A preview that drew nothing is not a look.
        assert "next" not in preview("deck.pptx", 0)
        assert "no ReviewWork" in build("deck-pages", "deck.pptx")["next"]
        first = preview("deck.pptx", 8)
        assert "next" not in first and first["contact_sheets"]
        assert build("deck-pages", "deck.pptx")["next"] == AFTER_THE_LOOK
        assert preview("deck.pptx", 8)["next"] == AFTER_THE_LOOK
    # A new request starts with no look; outside one, nothing is counted.
    with WorkspaceScope.track_extra_folders([]):
        assert "next" not in preview("deck.pptx", 8)
    assert "next" not in preview("deck.pptx", 8)
    assert "no ReviewWork" in build("deck-pages", "deck.pptx")["next"]

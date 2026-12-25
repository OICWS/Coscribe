"""The PowerPoint edits of the schema check, and the clean deck they run on."""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from pathlib import Path

from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Inches

from . import Call, Edit, tools_of

NAME = "input.pptx"

CONTENT = """# Harvest
A **good** year
---
# Fields
- North
- South
---
# Tons
| Field | Tons |
| --- | --- |
| North | 12 |
"""
CHART = "| Field | Wheat | Barley |\n| --- | --- | --- |\n| North | 12 | 9 |\n| South | 15 | 11 |"
PIE = "| Crop | Tons |\n| --- | --- |\n| Wheat | 27 |\n| Barley | 20 |"
BOX = {"left_in": 1, "top_in": 1, "width_in": 3, "height_in": 2}


def clean(folder: Path) -> None:
    deck = Presentation()
    first = deck.slides.add_slide(deck.slide_layouts[1])
    first.shapes.title.text = "Harvest report"
    first.placeholders[1].text_frame.text = "North gave more"
    first.placeholders[1].text_frame.add_paragraph().text = "South gave less"
    second = deck.slides.add_slide(deck.slide_layouts[5])
    second.shapes.title.text = "Tons by field"
    at = Inches(1), Inches(2), Inches(3), Inches(1)
    table = second.shapes.add_table(3, 3, *at).table
    for index, cell in enumerate(table.iter_cells()):
        cell.text = f"Cell {index}"
    second.shapes.add_picture(str(folder / "icon.png"), *at)
    second.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, *at).text_frame.text = "One box"
    second.shapes.add_shape(MSO_SHAPE.OVAL, *at).text_frame.text = "Other box"
    data = CategoryChartData()
    data.categories = ["North", "South"]
    data.add_series("Tons", (12, 9))
    second.shapes.add_chart(XL_CHART_TYPE.LINE, *at, data)
    second.notes_slide.notes_text_frame.text = "Say thanks"
    deck.save(str(folder / NAME))


def _find(path: Path, wanted: Callable[..., bool]) -> tuple[int, list[str]] | None:
    """The first slide with such a shape, and the indexes of all such shapes on it."""
    for number, slide in enumerate(Presentation(str(path)).slides, 1):
        if found := [str(i) for i, shape in enumerate(slide.shapes) if wanted(shape)]:
            return number, found
    return None


def _has_text(shape: object) -> bool:
    return bool(getattr(shape, "has_text_frame", False) and shape.text_frame.text.strip())  # type: ignore[attr-defined]


def _is_table(shape: object) -> bool:
    return bool(getattr(shape, "has_table", False))


def _is_picture(shape: object) -> bool:
    return hasattr(shape, "image") and hasattr(shape, "crop_left")


def _on_slide(tool: str, name: str = "", **args: object) -> Edit:
    call = (tool, {"path": NAME, "slide": 1, **args})
    return Edit(f"{tool} {name}".strip(), lambda _: iter([call]))


def _on_shape(
    tool: str, name: str = "", kind: Callable[..., bool] = _has_text, **args: object
) -> Edit:
    def calls(path: Path) -> Iterator[Call]:
        if found := _find(path, kind):
            slide, shapes = found
            yield tool, {"path": NAME, "slide": slide, "shape_index": shapes[0], **args}

    return Edit(f"{tool} {name}".strip(), calls)


def _several_slides(path: Path) -> bool:
    return len(Presentation(str(path)).slides) > 1


def _move(path: Path) -> Iterator[Call]:
    if _several_slides(path):
        yield "MoveSlide", {"path": NAME, "slide": 1, "new_position": 2}


def _delete(path: Path) -> Iterator[Call]:
    if _several_slides(path):
        yield "DeleteSlide", {"path": NAME, "slide": 1}


def _copy_format(path: Path) -> Iterator[Call]:
    found = _find(path, lambda shape: _has_text(shape) and not shape.is_placeholder)
    if found and len(found[1]) > 1:
        slide, (source, target, *_) = found
        yield (
            "CopyShapeFormat",
            {"path": NAME, "slide": slide, "source": source, "targets": [target]},
        )


def _find_and_replace(path: Path) -> Iterator[Call]:
    if found := _find(path, _has_text):
        slide, shapes = found
        shape = Presentation(str(path)).slides[slide - 1].shapes[int(shapes[0])]
        word = shape.text_frame.text.split()[0]
        yield "EditSlideText", {"path": NAME, "slide": 0, "find": word, "replace": "Changed"}


def _icon(path: Path) -> Iterator[Call]:
    yield "AddIcon", {"path": NAME, "slide": 1, "icon_name": "check"}
    last = len(Presentation(str(path)).slides[0].shapes) - 1
    args = {"path": NAME, "slide": 1, "shape_index": str(last), "color": "C00000"}
    yield "RecolorIcon", args


def _effects(path: Path) -> Iterator[Call]:
    if found := _find(path, _has_text):
        at = {"path": NAME, "slide": found[0], "shape_index": found[1][0]}
        for effect in ("shadow", "glow", "soft_edge"):
            yield "AddShapeEffect", {**at, "effect": effect}


def _animations(path: Path) -> Iterator[Call]:
    if found := _find(path, _has_text):
        at = {"path": NAME, "slide": found[0], "shape_index": found[1][0]}
        yield "AddAnimation", {**at, "animation": "entrance_fly"}
        yield "AddAnimation", {**at, "animation": "exit_fade", "trigger": "after-previous"}
        args = {"animation": "emphasis_spin", "trigger": "with-previous", "delay": 0.5}
        yield "AddAnimation", {**at, **args, "by_paragraph": True}


def _template(path: Path) -> Iterator[Call]:
    args = {"source_path": NAME, "template_id": "mine", "name": "Mine", "description": "Plain"}
    yield "ExtractTemplate", args
    count = len(Presentation(str(path)).slides)
    content = "\n---\n".join(f"# Slide {n}" for n in range(1, count + 1))
    yield "FillTemplate", {"path": "new.pptx", "template_id": "mine", "content": content}


def _build(name: str, **args: object) -> Edit:
    call = ("BuildPresentation", {"pages_dir": "pages", "path": "new.pptx", **args})
    return Edit(name, lambda _: iter([call]))


def _write(name: str, **args: object) -> Edit:
    call = ("WritePresentation", {"path": "new.pptx", "content": CONTENT, **args})
    return Edit(name, lambda _: iter([call]))


def _every_transition(path: Path) -> Iterator[Call]:
    """All of them on one deck, a slide each."""
    names = tools_of(path.parent)["ListSlideOptions"]("transitions")
    for number, name in enumerate(names, 1):
        yield "DuplicateSlide", {"path": NAME, "slide": number}
        yield "SetTransition", {"path": NAME, "slide": number, "transition": name}


def _every_animation(path: Path) -> Iterator[Call]:
    names = tools_of(path.parent)["ListSlideOptions"]("animations")
    for name in names:
        yield "AddAnimation", {"path": NAME, "slide": 1, "shape_index": "1", "animation": name}


# One deck each, on the clean file only: what they write doesn't depend on the file.
SWEEPS = [
    Edit("every transition", _every_transition),
    Edit("every animation", _every_animation),
]
CELLS = json.dumps([{"row": 0, "col": 0, "text": "A"}, {"row": 1, "col": 1, "text": "B"}])
FILLS = json.dumps([{"row": 0, "col": 0, "fill_color": "FFF2CC", "text": "A"}])
TEXTS = json.dumps(
    [
        {"slide": 1, "title": "Plan", "notes": "Greet"},
        {"slide": 1, "add_notes": "Thank"},
        {"slide": 1, "after": "North", "text": "East gave most", "bold": True},
        {"slide": 1, "paragraph": "East", "color": "C00000"},
        {"slide": 1, "paragraph": "South", "remove": True},
        {"slide": 2, "find_notes": "thanks", "replace": "hello"},
        {"slide": 1, "content": "- One\n  - Two"},
    ]
)
EDITS = [
    _write("write"),
    _write("write with a theme", theme="bg=0F172A,text=F8FAFC,accent=38BDF8,heading_font=Georgia"),
    _write("write on a template", template_path=NAME),
    _build("build"),
    _build("build on a template", template=NAME),
    Edit("a template of its own", _template),
    _on_slide("EditSlideText", "title", title="A new title"),
    _on_slide("EditSlideText", "body", content="- **One**\n- Two"),
    Edit(
        "EditSlideText several", lambda _: iter([("EditSlideText", {"path": NAME, "edits": TEXTS})])
    ),
    Edit("EditSlideText find", _find_and_replace),
    _on_slide("DuplicateSlide"),
    Edit("MoveSlide", _move),
    Edit("DeleteSlide", _delete),
    _on_shape("EditShape", "box", left_in=1, top_in=1.5, width_in=4, height_in=1, rotation=15),
    _on_shape("EditShape", "colours", fill_color="38BDF8", text_color="FFFFFF"),
    _on_shape("EditShape", "gradient", fill_color="38BDF8", fill_color_2="0F172A"),
    Edit("CopyShapeFormat", _copy_format),
    _on_shape("DeleteShape"),
    _on_slide("AddShape", **BOX, shape_type="RIGHT_ARROW", text="**Go**", fill_color="38BDF8"),
    _on_slide("AddFormula", **BOX, latex=r"\frac{-b \pm \sqrt{b^2-4ac}}{2a}"),
    _on_slide("AddFormula", "inline", **BOX, latex=r"\sum_{i=1}^{n} x_i", display=False),
    _on_shape("ReplaceImage", kind=_is_picture, image_path="picture.png"),
    _on_shape("CropImage", kind=_is_picture, crop_left=0.1, crop_top=0.2),
    Edit("RecolorIcon", _icon),
    _on_shape("EditTableCell", kind=_is_table, row=0, col=0, text="Changed"),
    _on_shape("EditTableCells", kind=_is_table, edits=CELLS),
    _on_shape("EditTableCells", "fill", kind=_is_table, edits=FILLS),
    _on_shape("MergeTableCells", kind=_is_table, start_row=0, start_col=0, end_row=1, end_col=1),
    *(
        _on_slide("AddSlideChart", kind, chart_type=kind, data=data, title="Crops")
        for kind, data in (("bar", CHART), ("line", CHART), ("pie", PIE))
    ),
    _on_slide("AddSlideImage", image_path="picture.png", width=2),
    _on_slide("SetSlideBackground", image_path="picture.png"),
    _on_slide("AddTextBackdrop"),
    Edit("AddShapeEffect", _effects),
    _on_shape("EditSlideXml", xpath="//p:cNvPr", set_attributes="descr=A field"),
    _on_slide("SetSpeakerNotes", notes="First.\nSecond."),
    _on_slide("SetTransition", transition="morph"),
    Edit("AddAnimation", _animations),
    _on_slide("AddAudio", audio_path="sound.wav"),
    _on_slide("AddAudio", "on click", audio_path="sound.wav", trigger="on-click", hidden=True),
    _on_slide("AddVideo", **BOX, video_path="clip.mp4"),
    _on_slide(
        "AddVideo", "in a phone", **BOX, video_path="clip.mp4", start="on-click", frame="phone"
    ),
    _on_shape("AddLink", url="https://example.org"),
    _on_shape("AddLink", "to a slide", url="#slide-1"),
    Edit(
        "EditThemeColors",
        lambda _: iter([("EditThemeColors", {"path": NAME, "colors": "accent1=0F6B5C"})]),
    ),
]

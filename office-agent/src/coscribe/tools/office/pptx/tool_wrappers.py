"""The deck tools as plain functions over one toolkit, with the descriptions the model reads."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any, Literal

from ....runtime import tool_metadata
from ..._revisions import office_tools_with_revisions
from .toolkit import PresentationToolkit
from .wrappers_design import build_design_tools
from .wrappers_images import build_images_tools
from .wrappers_review import SCOPE_NOTE, build_review_tools
from .wrappers_shapes import build_shapes_tools
from .wrappers_templates import build_templates_tools
from .wrappers_xml_animation import build_xml_animation_tools

# Tool order and risk, fixed: the tool list is provider-cached, so a reorder costs a cache miss.
_TOOLS: tuple[tuple[str, Literal["READ", "WRITE_LOCAL"]], ...] = (
    ("ReadPresentation", "READ"),
    ("PreviewSlides", "READ"),
    ("WritePresentation", "WRITE_LOCAL"),
    ("FillTemplate", "WRITE_LOCAL"),
    ("ExtractTemplate", "WRITE_LOCAL"),
    ("EditSlideText", "WRITE_LOCAL"),
    ("DeleteSlide", "WRITE_LOCAL"),
    ("DuplicateSlide", "WRITE_LOCAL"),
    ("MoveSlide", "WRITE_LOCAL"),
    ("ListShapes", "READ"),
    ("EditShape", "WRITE_LOCAL"),
    ("CopyShapeFormat", "WRITE_LOCAL"),
    ("DeleteShape", "WRITE_LOCAL"),
    ("ListSlideOptions", "READ"),
    ("AddShape", "WRITE_LOCAL"),
    ("AddFormula", "WRITE_LOCAL"),
    ("ReplaceImage", "WRITE_LOCAL"),
    ("CropImage", "WRITE_LOCAL"),
    ("AddIcon", "WRITE_LOCAL"),
    ("RecolorIcon", "WRITE_LOCAL"),
    ("EditTableCell", "WRITE_LOCAL"),
    ("MergeTableCells", "WRITE_LOCAL"),
    ("AddSlideChart", "WRITE_LOCAL"),
    ("AddSlideImage", "WRITE_LOCAL"),
    ("SetSlideBackground", "WRITE_LOCAL"),
    ("AddTextBackdrop", "WRITE_LOCAL"),
    ("AddShapeEffect", "WRITE_LOCAL"),
    ("ReadSlideXml", "READ"),
    ("EditSlideXml", "WRITE_LOCAL"),
    ("SetSpeakerNotes", "WRITE_LOCAL"),
    ("SetTransition", "WRITE_LOCAL"),
    ("AddAnimation", "WRITE_LOCAL"),
    ("AddAudio", "WRITE_LOCAL"),
    ("AddVideo", "WRITE_LOCAL"),
    ("AddLink", "WRITE_LOCAL"),
    ("ReadThemeColors", "READ"),
    ("EditThemeColors", "WRITE_LOCAL"),
    ("ReadPresentationDesign", "READ"),
    ("MeasurePicture", "READ"),
    # Appended, not inserted beside EditTableCell: every earlier schema keeps its cached prefix.
    ("EditTableCells", "WRITE_LOCAL"),
)


def build_presentation_tools(
    root: str | Path,
    *,
    state_dir: str | Path | None = None,
    custom_templates_dir: str | Path | None = None,
    extra_readable: Sequence[str | Path] = (),
    extra_writable: Sequence[str | Path] = (),
) -> list[Callable[..., Any]]:
    """Return the tool callables the Coordinator agent can call, bound to `root`
    (plus any user-configured extra_readable/extra_writable directories)."""
    toolkit = PresentationToolkit(
        root,
        state_dir=state_dir,
        custom_templates_dir=custom_templates_dir,
        extra_readable=extra_readable,
        extra_writable=extra_writable,
    )
    tools = {
        **build_design_tools(toolkit),
        **build_images_tools(toolkit),
        **build_review_tools(toolkit),
        **build_shapes_tools(toolkit),
        **build_templates_tools(toolkit),
        **build_xml_animation_tools(toolkit),
    }
    registered = [
        tool_metadata(
            tools[name],
            name=name,
            risk_category=risk,
            category="documents",
            standing_note=SCOPE_NOTE if name == "ReadPresentation" else None,
        )
        for name, risk in _TOOLS
    ]
    return office_tools_with_revisions(registered, toolkit._scope)

"""Preview metrics and scaling shared with the PowerPoint compiler."""

from ._native_svg.svg_to_pptx.drawingml.elements import _textbox_padding
from ._native_svg.svg_to_pptx.drawingml.text_baseline import drawingml_text_baseline_offset
from ._native_svg.svg_to_pptx.drawingml.utils import estimate_text_cluster_widths, parse_font_family
from ._page_scale import scale_charts, scale_drawing

__all__ = [
    "chart_color",
    "drawingml_text_baseline_offset",
    "estimate_text_cluster_widths",
    "parse_font_family",
    "scale_charts",
    "scale_drawing",
    "text_frame_room",
]


def text_frame_room(font_size: float) -> float:
    """The room the compiler leaves between an SVG text and each side of its frame, in px of a
    1280-wide page."""
    return _textbox_padding(font_size)


def chart_color(index: int) -> str:
    """Return the compiler's default series colour as RGB hex digits."""
    from ._native_svg.svg_to_pptx.native_objects.chart_data import _DEFAULT_CHART_COLORS

    return str(_DEFAULT_CHART_COLORS[index % len(_DEFAULT_CHART_COLORS)])

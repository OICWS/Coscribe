"""Which layout of a deck a new slide goes on."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from pptx.presentation import Presentation as PresentationType

# What a layout says it is for (`p:sldLayout/@type`).
TITLE_AND_CONTENT_LAYOUT = "obj"
TITLE_ONLY_LAYOUT = "titleOnly"
TWO_CONTENT_LAYOUT = "twoObj"

# The share of the slide that a placeholder needs to hold a slide's text or one of two columns.
_LEAST_ROOM = 0.1

# Where the content is, as shares of the slide's width and height, measured on python-pptx's own
# "Title and Content" layout.
MARGIN_FRACTION = 0.05
CONTENT_TOP_FRACTION = 0.2333
CONTENT_BOTTOM_FRACTION = 0.9
_GAP_FRACTION = 0.02

# PowerPoint keeps this index for the title, on every layout.
TITLE_IDX = 0


def body_placeholders(slide: Any) -> list[Any]:
    """Every placeholder that takes a slide's text, of a slide or of a layout."""
    from pptx.enum.shapes import PP_PLACEHOLDER

    eligible = {PP_PLACEHOLDER.BODY, PP_PLACEHOLDER.OBJECT, PP_PLACEHOLDER.SUBTITLE}
    return [
        placeholder
        for placeholder in slide.placeholders
        if placeholder.placeholder_format.idx != TITLE_IDX
        and placeholder.placeholder_format.type in eligible
        and placeholder.has_text_frame
    ]


def _area(shape: Any) -> int:
    return (shape.width or 0) * (shape.height or 0)


def text_areas(prs: PresentationType, slide: Any, count: int) -> list[Any]:
    """The `count` largest text placeholders of a slide or a layout, from left to right; fewer when
    the rest are lines for a caption or a date, which are no place for a slide's text."""
    least = (prs.slide_width or 1) * (prs.slide_height or 1) * _LEAST_ROOM
    large = [body for body in body_placeholders(slide) if _area(body) >= least]
    chosen = sorted(large, key=_area, reverse=True)[:count]
    return sorted(chosen, key=lambda body: (body.left or 0, body.top or 0))


def title_bottom(slide: Any) -> int:
    """Where the title of a slide or a layout ends; 0 without one."""
    for shape in slide.placeholders:
        if shape.placeholder_format.idx == TITLE_IDX:
            return (shape.top or 0) + (shape.height or 0)
    return 0


def content_area(prs: PresentationType, slide: Any) -> tuple[int, int, int, int]:
    """(left, top, width, height) in EMU for what is drawn on the slide below its title. A title
    in the lower half (a slide of the person's own, never a new one) does not move it."""
    # python-pptx gives None only for a deck without a size; these are its own default's.
    slide_width, slide_height = prs.slide_width or 9144000, prs.slide_height or 6858000
    top, title = int(slide_height * CONTENT_TOP_FRACTION), title_bottom(slide)
    moves = top < title <= slide_height / 2
    lower = title + int(slide_height * _GAP_FRACTION) - top if moves else 0
    return (
        int(slide_width * MARGIN_FRACTION),
        top + lower,
        int(slide_width * (1 - 2 * MARGIN_FRACTION)),
        int(slide_height * (CONTENT_BOTTOM_FRACTION - CONTENT_TOP_FRACTION)) - lower,
    )


def layout_for(
    prs: PresentationType, kind: str, title: str, contents: int, *, drawn: bool = False
) -> Any:
    """The template's layout of this kind that the slide fits on, else the one that fits best: a
    company's template has layouts and an order of its own, and may not say their kind. `drawn`
    content (a table, cards) goes below the title, which then has to be in the upper half."""
    from pptx.enum.shapes import PP_PLACEHOLDER

    slide_height = prs.slide_height or 1

    def rank(layout: Any) -> tuple[bool, bool, int, int, int] | None:
        said = layout.element.get("type")
        placeholders = list(layout.placeholders)
        titled = any(p.placeholder_format.idx == TITLE_IDX for p in placeholders)
        bodies = text_areas(prs, layout, contents)
        if len(bodies) < contents or (title and not titled):
            return None
        # A centred title belongs to an opening slide, vertical text to a language written so.
        if said != kind and any(
            p.placeholder_format.type == PP_PLACEHOLDER.CENTER_TITLE
            or p.element.ph.get("orient") == "vert"
            for p in placeholders
        ):
            return None
        if drawn and title_bottom(layout) > slide_height / 2:
            return None
        room = min((_area(body) for body in bodies), default=0)
        # A title that ends where titles usually do is as good as one above it.
        low = max(title_bottom(layout) - int(slide_height * CONTENT_TOP_FRACTION), 0)
        prompts = len(list(layout.iter_cloneable_placeholders()))
        return said != kind, said in ("title", "secHead"), low, -room, prompts

    layouts = [layout for master in prs.slide_masters for layout in master.slide_layouts]
    ranked = [(place, index) for index, layout in enumerate(layouts) if (place := rank(layout))]
    if ranked:
        return layouts[min(ranked)[1]]
    needs = " and ".join(
        ["a title placeholder" + " in the upper half" * drawn] * (bool(title) or drawn)
        + [f"{contents} large text placeholder{'s' * (contents > 1)}"] * bool(contents)
    )
    names = ", ".join(repr(layout.name) for layout in layouts[:12]) or "none"
    instead = "Leave out layout: two-column for it, use" if contents > 1 else "Use"
    raise ValueError(
        f"The slide {title!r} needs a slide layout with {needs}, and the template has none for "
        f"content. Its layouts: {names}. Nothing was written. {instead} another template, or add "
        "such a layout to this one in PowerPoint."
    )

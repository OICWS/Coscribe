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


def layout_for(prs: PresentationType, kind: str, title: str, contents: int) -> Any:
    """The template's layout of this kind that the slide fits on, else the one that fits best: a
    company's template has layouts and an order of its own, and may not say their kind."""
    from pptx.enum.shapes import PP_PLACEHOLDER

    slide_height = prs.slide_height or 1
    slide_area = (prs.slide_width or 1) * slide_height

    def rank(layout: Any) -> tuple[bool, bool, bool, int, int] | None:
        said = layout.element.get("type")
        placeholders = list(layout.placeholders)
        heading = next((p for p in placeholders if p.placeholder_format.idx == TITLE_IDX), None)
        bodies = body_placeholders(layout)[:contents]
        if len(bodies) < contents or (title and heading is None):
            return None
        room = min(((body.width or 0) * (body.height or 0) for body in bodies), default=0)
        if said != kind and (
            # A line for a caption or a date is no place for a slide's text.
            (contents and room < slide_area * _LEAST_ROOM)
            # A centred title belongs to an opening slide, vertical text to a language written so.
            or any(
                p.placeholder_format.type == PP_PLACEHOLDER.CENTER_TITLE
                or p.element.ph.get("orient") == "vert"
                for p in placeholders
            )
        ):
            return None
        low = heading is not None and (heading.top or 0) + (heading.height or 0) > slide_height / 2
        prompts = len(list(layout.iter_cloneable_placeholders()))
        return said != kind, said in ("title", "secHead"), low, -room, prompts

    layouts = [layout for master in prs.slide_masters for layout in master.slide_layouts]
    ranked = [(place, index) for index, layout in enumerate(layouts) if (place := rank(layout))]
    if ranked:
        return layouts[min(ranked)[1]]
    needs = " and ".join(
        ["a title placeholder"] * bool(title)
        + [f"{contents} large text placeholder{'s' * (contents > 1)}"] * bool(contents)
    )
    names = ", ".join(repr(layout.name) for layout in layouts[:12]) or "none"
    instead = "Leave out layout: two-column for it, use" if contents > 1 else "Use"
    raise ValueError(
        f"The slide {title!r} needs a slide layout with {needs}, and the template has none for "
        f"content. Its layouts: {names}. Nothing was written. {instead} another template, or add "
        "such a layout to this one in PowerPoint."
    )

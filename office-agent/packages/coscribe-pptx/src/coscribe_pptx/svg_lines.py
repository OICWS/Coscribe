"""Recognise the paragraph boundaries made by the SVG compiler."""

from __future__ import annotations

import math

from lxml import etree

from .compiler import EMU_PER_PX

SVG = "{http://www.w3.org/2000/svg}"


def paragraphs(leaf: etree._Element) -> bool:
    """Only the compiler's simple line arrangement has a known line advance."""
    if leaf.tag != SVG + "text" or leaf.text or len(leaf) < 2 or not leaf.get("x"):
        return False
    for i, span in enumerate(leaf):
        if span.tag != SVG + "tspan" or span.get("x") != leaf.get("x") or span.tail:
            return False
        if not i:
            if set(span.attrib) != {"x"}:
                return False
        elif (
            set(span.attrib) != {"x", "dy", "data-paragraph-soft-break"}
            or span.get("data-paragraph-soft-break") != "0"
        ):
            return False
    return True


def advance(leaf: etree._Element, height: str, size: float, scale: float) -> float | None:
    """Keep the requested line-height ratio when a new font size moves the baselines."""
    if not paragraphs(leaf):
        return None
    try:
        value = float(height) * size
    except ValueError:
        return None
    if not math.isfinite(value) or value <= 0:
        return None
    # Round before serializing the SVG. A half-hundredth of a point can
    # otherwise round in opposite directions in the two independent builds.
    points = round(value / scale * (EMU_PER_PX / 127))
    for line in leaf[1:]:
        line.set("dy", f"{points * 127 / EMU_PER_PX:.12g}")
    return value

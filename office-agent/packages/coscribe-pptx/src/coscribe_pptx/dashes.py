"""A dashed outline as one of PowerPoint's own dash styles.

The emitter writes an SVG `stroke-dasharray` as a custom dash (`a:custDash`), in multiples of the
line's width. PowerPoint's Dash type menu shows that line as a custom pattern, and a reader that
looks only at `a:prstDash`, as a tool or a person checking the style does, sees a solid line. So
a pattern near one of the presets becomes that preset; one far from all of them keeps its own.
"""

from __future__ import annotations

import math
from typing import Any

_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
# Dash and space lengths in line widths, from the descriptions of ST_PresetLineDashVal
# (ECMA-376 Part 1, 20.1.10.48).
_PRESETS: dict[str, tuple[float, ...]] = {
    "sysDot": (1, 1),
    "sysDash": (3, 1),
    "dot": (1, 3),
    "dash": (4, 3),
    "lgDash": (8, 3),
    "sysDashDot": (3, 1, 1, 1),
    "dashDot": (4, 3, 1, 3),
    "lgDashDot": (8, 3, 1, 3),
    "sysDashDotDot": (3, 1, 1, 1, 1, 1),
    "lgDashDotDot": (8, 3, 1, 3, 1, 3),
}
# The summed distance, in natural-log steps, past which a pattern keeps its own lengths: about a
# factor of 2.7 on one length, where a preset would look like another pattern.
_FURTHEST = 1.0


def preset_dashes(element: Any) -> None:
    """Replace each custom dash under `element` that is near a preset with that preset."""
    for custom in list(element.iter(f"{_A}custDash")):
        preset = nearest_preset(_lengths(custom))
        if preset is None:
            continue
        replacement = custom.makeelement(f"{_A}prstDash", {"val": preset})
        custom.getparent().replace(custom, replacement)


def nearest_preset(lengths: tuple[float, ...]) -> str | None:
    """The preset whose dash and space lengths (in line widths) are nearest these, if near."""
    if not lengths or any(length <= 0 for length in lengths):
        return None
    best, distance = None, _FURTHEST
    for name, preset in _PRESETS.items():
        if len(preset) != len(lengths):
            continue
        apart = sum(abs(math.log(a / b)) for a, b in zip(lengths, preset, strict=True))
        if apart <= distance:
            best, distance = name, apart
    return best


def _lengths(custom: Any) -> tuple[float, ...]:
    lengths: list[float] = []
    for stop in custom.iterfind(f"{_A}ds"):
        # Thousandths of a percent of the line width: 100000 is one width.
        lengths += [int(stop.get("d", "0")) / 100000, int(stop.get("sp", "0")) / 100000]
    return tuple(lengths)

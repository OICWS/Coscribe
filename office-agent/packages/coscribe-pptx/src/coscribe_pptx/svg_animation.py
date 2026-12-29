"""Store click order separately from SVG paint order, even for repeated targets."""

from __future__ import annotations

import json
from typing import Any
from xml.etree import ElementTree as ET

from .animation import ANIMATIONS, TRIGGERS, add_animation_step, ensure_paragraph_build
from .xmlns import A_NS, P_NS


def _steps(root: ET.Element) -> list[dict[str, Any]]:
    steps = json.loads(root.get("data-build-ins", "[]"))
    if not isinstance(steps, list) or any(not isinstance(s, dict) for s in steps):
        raise ValueError("expected a list of build-ins")
    return steps


def append(root: ET.Element, step: dict[str, Any]) -> None:
    steps = _steps(root)
    steps.append(step)
    root.set("data-build-ins", json.dumps(steps, ensure_ascii=False, separators=(",", ":")))


def apply(slide: Any, root: ET.Element) -> None:
    """Only top-level shapes can build in. Reusing a number after moving or
    replacing an object must never give the effect to its new occupant."""
    shapes = {
        int(identity.get("id")): identity
        for identity in slide.element.findall(
            f"{{{P_NS}}}cSld/{{{P_NS}}}spTree/*/*/{{{P_NS}}}cNvPr"
        )
    }
    for step in _steps(root):
        number, name = step["shape"], step["name"]
        animation, trigger = step["animation"], step["trigger"]
        duration, delay = step["duration_ms"], step["delay_ms"]
        by_paragraph = step["by_paragraph"]
        if (
            type(number) is not int
            or number not in shapes
            or shapes[number].get("name") != name
            or animation not in ANIMATIONS
            or trigger not in TRIGGERS
            or type(duration) is not int
            or duration < 1
            or type(delay) is not int
            or delay < 0
            or not isinstance(by_paragraph, bool)
        ):
            raise ValueError("invalid build-in target or preset")
        shape = shapes[number].getparent().getparent()
        args = (slide.element, number, animation, duration, trigger, delay)
        if not by_paragraph:
            add_animation_step(*args, None)
            continue
        indexes = [
            i
            for i, paragraph in enumerate(shape.findall(f"{{{P_NS}}}txBody/{{{A_NS}}}p"))
            if any((text.text or "").strip() for text in paragraph.iter(f"{{{A_NS}}}t"))
        ]
        if not indexes:
            raise ValueError("empty paragraph build-in")
        for index in indexes:
            add_animation_step(*args, index)
        ensure_paragraph_build(slide.element.find(f"{{{P_NS}}}timing"), number)

"""Effective paragraph outlines for the boundaries of a Word section."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from typing import Any

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


class UnclearOutline(ValueError):
    """A section scope cannot be safely inferred from these paragraph properties."""


def _value(parent: Any, path: str) -> str | None:
    nodes = parent.findall(path)
    if not nodes:
        return None
    value = nodes[0].get(f"{_W}val")
    if len(nodes) != 1 or not isinstance(value, str):
        raise UnclearOutline(
            "Cannot determine the paragraph outline: conflicting or missing metadata"
        )
    return value


def _level(value: str) -> int | None:
    if not re.fullmatch(r"[+]?[0-9]+", value) or not 0 <= int(value) <= 9:
        raise UnclearOutline(f"Cannot determine the paragraph outline: invalid level {value!r}")
    return None if int(value) == 9 else int(value) + 1


def paragraph_levels(document: Any) -> Callable[[Any], int | None]:
    """Read direct formatting first; a body level (9) cancels an inherited heading."""
    styles = document.styles
    by_id: dict[str, list[Any]] = {}
    for style in styles:
        if style.type == 1:  # WD_STYLE_TYPE.PARAGRAPH
            by_id.setdefault(style.style_id, []).append(style)
    default = styles.default(1)
    defaults = f"{_W}docDefaults/{_W}pPrDefault/{_W}pPr/{_W}outlineLvl"
    outline = f"{_W}pPr/{_W}outlineLvl"
    cached: dict[str | None, int | None] = {}

    def style_level(key: str | None) -> int | None:
        seen: set[str] = set()
        builtin = None
        while key is not None:
            candidates = by_id.get(key, [])
            if key in seen or len(candidates) != 1:
                raise UnclearOutline(
                    f"Cannot determine the paragraph outline: unresolved style {key!r}"
                )
            seen.add(key)
            style = candidates[0]
            if (value := _value(style.element, outline)) is not None:
                return _level(value)
            if not builtin:
                builtin = re.fullmatch(r"heading ([1-9])", style.name or "", re.IGNORECASE)
            key = _value(style.element, f"{_W}basedOn")
        if builtin:
            return int(builtin[1])
        value = _value(styles.element, defaults)
        return _level(value) if value is not None else None

    def resolve(element: Any) -> int | None:
        if (value := _value(element, outline)) is not None:
            return _level(value)
        key = _value(element, f"{_W}pPr/{_W}pStyle")
        if key is None and default is not None:
            key = default.style_id
        if key not in cached:
            cached[key] = style_level(key)
        return cached[key]

    return resolve


def _wrapped_paragraphs(section: list[Any]) -> Iterator[Any]:
    pending = [(node, False) for node in section]
    while pending:
        node, inside_control = pending.pop()
        if node.tag == f"{_W}p":
            # Don't descend into inline layout (e.g. paragraphs inside a text box).
            if inside_control:
                yield node
        elif node.tag != f"{_W}tbl":
            # Walk nested wrappers but not table cells, which are a different outline.
            nested = inside_control or node.tag == f"{_W}sdt"
            pending.extend((child, nested) for child in node)


def check_content_control_boundaries(
    document: Any, section: list[Any], level: int, what: str
) -> None:
    """An indivisible body-level control cannot straddle a heading boundary."""
    from ._xml import _toc_result_paragraphs

    resolve = None
    toc_entries: set[Any] = set()
    for node in _wrapped_paragraphs(section):
        if resolve is None:
            resolve = paragraph_levels(document)
            toc_entries = _toc_result_paragraphs(document.element.body)
        if node in toc_entries:
            continue
        try:
            candidate = resolve(node)
        except UnclearOutline as exc:
            raise ValueError(f"{what} crosses a content control with an uncertain outline") from exc
        if candidate is not None and candidate <= level:
            raise ValueError(f"{what} crosses a section heading inside a content control")

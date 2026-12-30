"""A symbol is addressed in the source SVG, even when it shares a section drawing."""

from __future__ import annotations

import hashlib
import math
import re
from dataclasses import dataclass
from typing import Any
from xml.etree import ElementTree as ET

from lxml import etree

from .compiler import SVG_NS
from .icons import icons

_GROUP = f"{{{SVG_NS}}}g"
_USE = f"{{{SVG_NS}}}use"
_INK = {"id", "stroke", "fill", "color", "stroke-width"}
_SYMBOL = _INK | {"data-icon", "x", "y", "width", "height"}
_CONTAINER = _INK | {"transform", "font-size", "font-family", "font-weight", "text-anchor"}


def anonymous_key(revision: str, parent: str | None, xml: bytes) -> str:
    canonical = ET.canonicalize(xml, rewrite_prefixes=True)
    seed = f"{revision}:{parent}:{canonical}".encode()
    return "anon:" + hashlib.sha256(seed).hexdigest()


@dataclass(frozen=True)
class Symbol:
    element: Any
    parent: str | None
    refusal: str | None


def source_symbols(svg: str, revision: str) -> dict[str, Symbol]:
    """Match original symbols before geometry or tspan normalization. Never guess by index."""
    if "data-icon" not in svg:
        return {}
    root = etree.fromstring(svg.encode(), etree.XMLParser(resolve_entities=False, no_network=True))
    protected = any(
        elem.tag in {f"{{{SVG_NS}}}style", f"{{{SVG_NS}}}animate", f"{{{SVG_NS}}}set"}
        for elem in root.iter()
    )
    references = {
        value[1:]
        for elem in root.iter()
        for attr, value in elem.attrib.items()
        if attr.rsplit("}", 1)[-1] == "href" and value.startswith("#")
    }
    references.update(re.findall(r"url\(\s*['\"]?#([^)'\"\s]+)", svg))
    symbols: dict[str, Symbol] = {}

    def visit(group: Any, parent: str | None, reason: str | None) -> None:
        for element in group:
            if element.tag not in {_GROUP, _USE}:
                continue
            name = element.get("id")
            key = (
                "svg:" + name
                if name
                else anonymous_key(revision, parent, etree.tostring(element, with_tail=False))
            )
            refusal = reason
            if any(attr in element.attrib for attr in ("locked", "data-locked")):
                refusal = "locked"
            if element.get("data-owner", "page") != "page":
                refusal = "inherited"
            if name in references:
                refusal = "referenced"
            if element.tag == _GROUP:
                if set(element.attrib) - _CONTAINER:
                    refusal = refusal or "unsupported_group"
                visit(element, key, refusal)
            elif element.get("data-icon"):
                icon = element.get("data-icon").removeprefix("tabler-outline/")
                if (
                    not parent
                    or icon not in icons()
                    or len(element)
                    or set(element.attrib) - _SYMBOL
                ):
                    refusal = refusal or "unsupported_symbol"
                if key in symbols:
                    raise ValueError("ambiguous generated object identity")
                symbols[key] = Symbol(element, parent, refusal)

    unsafe = protected or set(root.attrib) - (_CONTAINER | {"viewBox", "width", "height"})
    visit(root, None, "unsupported_context" if unsafe or root.get("transform") else None)
    return symbols


def change_symbol(
    symbol: Symbol, key: str, action: str, x: float | None, y: float | None, color: str | None
) -> tuple[str, str | None]:
    target = symbol.element
    tree = target.getroottree()
    if action == "delete" and x is None and y is None and color is None:
        # A scale-only wrapper becomes invalid SVG input for the compiler when empty.
        parent = target.getparent()
        while parent.tag == _GROUP and len(parent) == 1 and not (parent.text or "").strip():
            target = parent
            parent = target.getparent()
        previous = target.getprevious()
        if previous is None:
            parent.text = (parent.text or "") + (target.tail or "")
        else:
            previous.tail = (previous.tail or "") + (target.tail or "")
        parent.remove(target)
        return etree.tostring(tree, encoding="unicode"), None
    if action == "move" and color is None and x is not None and y is not None:
        if not all(math.isfinite(v) for v in (x, y)):
            raise ValueError("invalid icon position")
        target.set("x", str(x))
        target.set("y", str(y))
    elif (
        action == "tint"
        and x is None
        and y is None
        and color
        and re.fullmatch("#[0-9a-fA-F]{6}", color)
    ):
        target.set("stroke", color)
    else:
        raise ValueError("invalid icon edit")
    if not target.get("id"):
        target.set("id", "icon-" + key.removeprefix("anon:")[:24])
    return etree.tostring(tree, encoding="unicode"), "svg:" + target.get("id")

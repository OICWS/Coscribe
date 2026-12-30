"""Give the SVG of an icon one colour. PowerPoint shows a picture's SVG and keeps the bitmap
beside it only for older versions, so both have to change."""

from __future__ import annotations

import re
from typing import Any

from lxml import etree
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.opc.package import Part

from .verification import SVG_EXTENSION
from .xmlns import R_NS

_EMBED = f"{{{R_NS}}}embed"
_PAINTED = ("fill", "stroke", "stop-color", "color")
# What these draw does not come from one colour.
_MIXED = {"image", "pattern", "foreignObject", "filter", "mask", "script"}
_DECLARATION = re.compile(r"(?<![\w-])(fill|stroke|stop-color|color)(\s*:\s*)([^;}!]+)", re.I)
_PLAIN = re.compile(r"#[0-9a-f]{3}|#[0-9a-f]{6}|[a-z]+|rgb\([^)]*\)|hsl\([^)]*\)", re.I)
_KEPT = {"none", "transparent", "currentcolor", "inherit", "context-fill", "context-stroke"}


def _paint(value: str, colour: str) -> str:
    text = value.strip()
    if text.lower() in _KEPT or re.fullmatch(r"url\(\s*['\"]?#[^)]*\)", text):
        return value
    if not _PLAIN.fullmatch(text) or "/" in text or text.count(",") > 2:
        raise ValueError(
            f"This icon's SVG uses a colour that can't be replaced safely ({text}). Replace the "
            "picture with ReplaceImage instead."
        )
    return colour


def recolour_svg(blob: bytes, colour: str) -> bytes:
    """Everything the SVG draws in `colour`, with its gaps and opacities as they are."""
    parser = etree.XMLParser(resolve_entities=False, no_network=True)
    root = etree.fromstring(blob, parser)
    new = f"#{colour.upper()}"

    def declared(match: re.Match[str]) -> str:
        return match[1] + match[2] + _paint(match[3], new)

    for node in root.iter():
        if not isinstance(node.tag, str):
            continue
        name = etree.QName(node).localname
        if name in _MIXED:
            raise ValueError(
                f"This icon's SVG is more than one colour can describe (it has a <{name}>). "
                "Replace the picture with ReplaceImage instead."
            )
        for attribute in _PAINTED:
            if node.get(attribute) is not None:
                node.set(attribute, _paint(node.get(attribute), new))
        if node.get("style"):
            node.set("style", _DECLARATION.sub(declared, node.get("style")))
        if name == "style" and node.text:
            node.text = _DECLARATION.sub(declared, node.text)
    # SVG draws in black what names no colour, and `currentColor` is black too.
    for attribute in ("fill", "color"):
        if root.get(attribute) is None:
            root.set(attribute, new)
    return bytes(etree.tostring(root, xml_declaration=True, encoding="UTF-8"))


def _extension(picture: Any) -> Any | None:
    found = picture._element.blipFill.blip.xpath(f"./a:extLst/a:ext[@uri='{SVG_EXTENSION}']")
    return found[0] if found else None


def _svg_reference(picture: Any) -> Any | None:
    extension = _extension(picture)
    if extension is None:
        return None
    return next((node for node in extension.iter() if node.get(_EMBED) is not None), None)


def recolour_picture_svg(picture: Any, colour: str) -> None:
    """Recolour the SVG behind the picture, if it has one, as a part of its own: another picture
    may show the same one."""
    reference = _svg_reference(picture)
    if reference is None:
        return
    part, package = picture.part, picture.part.package
    old = part.related_part(reference.get(_EMBED))
    new = recolour_svg(old.blob, colour)
    if new != old.blob:
        name = package.next_image_partname("svg")
        svg = Part(name, "image/svg+xml", package, new)
        reference.set(_EMBED, part.relate_to(svg, RT.IMAGE))


def drop_picture_svg(picture: Any) -> None:
    """A picture that gets another bitmap must not go on showing the SVG of the old one."""
    extension = _extension(picture)
    if extension is not None:
        extensions = extension.getparent()
        extensions.remove(extension)
        if not len(extensions):
            extensions.getparent().remove(extensions)

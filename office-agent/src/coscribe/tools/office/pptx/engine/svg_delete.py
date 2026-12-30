"""Project deletion of one named section object onto a single SVG leaf."""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path

from coscribe_pptx import convert_page
from coscribe_pptx.retired_shapes import RETIRED, retired_ids
from lxml import etree

from .object_ids import bind_ids
from .svg_objects import Change, Changed, _box, _style
from .svg_text import canonical, find_owners, parse

_LEAVES = ("text", "rect", "circle", "ellipse", "line")


def _remove(parent: etree._Element, child: etree._Element) -> None:
    # DOM remove() leaves the following line break on the parent.
    tail, previous = child.tail, child.getprevious()
    parent.remove(child)
    if tail:
        if previous is None:
            parent.text = (parent.text or "") + tail
        else:
            previous.tail = (previous.tail or "") + tail


def project(
    page: Path, slide: str, original: str, submitted: str, root: Path, scale: float, key: str
) -> Changed | None:
    source = page.read_text(encoding="utf-8")
    try:
        section, _ = convert_page(source, svg_dir=page.parent, resource_root=root)
    except (ValueError, SyntaxError):
        return None
    raw = parse(section)
    before = deepcopy(raw)
    bind_ids(before, slide)
    if canonical(before) != canonical(parse(original)):
        return None
    targets = [child for child in before if child.get("id") == key]
    if len(targets) != 1:
        return None
    target = targets[0]
    frame = _box(_style(target))
    if frame is None:
        return None
    index = before.index(target)
    expected, actual = deepcopy(before), parse(submitted)
    expected.remove(expected[index])
    if canonical(actual) != canonical(expected):
        expected = deepcopy(before)
        _remove(expected, expected[index])
        if canonical(actual) != canonical(expected):
            return None

    svg = parse(source)
    owners = find_owners(svg, page, slide, root, before, tags=_LEAVES)
    if owners is None or key not in owners:
        return None
    leaf = owners[key]
    if leaf.get("id") is None:
        if any(n.get("id") == key for n in svg.iter()):
            return None
        leaf.set("id", key)
    labelled = etree.tostring(svg, encoding="unicode")
    leaf.getparent().remove(leaf)
    result = etree.tostring(svg, encoding="unicode")
    try:
        converted, _ = convert_page(result, svg_dir=page.parent, resource_root=root)
    except (ValueError, SyntaxError):
        return None
    # The original projection has no temporary editor IDs. Compare all
    # surviving objects in order, including each authored name.
    raw.remove(raw[index])
    if canonical(raw) != canonical(parse(converted)):
        return None
    return Changed(result, labelled, (Change(key, frame, frame),), scale)


def reserve(source: str, number: str) -> str:
    root = parse(source)
    ids = retired_ids(root.get(RETIRED, "")) | {int(number)}
    root.set(RETIRED, " ".join(str(n) for n in sorted(ids)))
    text: str = etree.tostring(root, encoding="unicode")
    return text

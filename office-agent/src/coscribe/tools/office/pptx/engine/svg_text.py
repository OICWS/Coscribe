"""Reverse a plain section text edit only when the SVG projection proves its owner."""

from pathlib import Path

from coscribe_pptx import convert_page, inspect_page
from coscribe_pptx.section_format import SectionError
from coscribe_pptx.text_layout import line_profile
from lxml import etree

from .object_ids import bind_ids

# The objects that stand for one source element each. A drawing can hold several.
_OWN = {"p", "x-shape", "img"}
SVG = "{http://www.w3.org/2000/svg}"


def parse(xml: str) -> etree._Element:
    return etree.fromstring(xml.encode(), etree.XMLParser(resolve_entities=False, no_network=True))


def canonical(root: etree._Element) -> bytes:
    data: bytes = etree.tostring(root, method="c14n")
    return data


def _changes(before: etree._Element, after: etree._Element) -> dict[str, str] | None:
    if len(before) != len(after):
        return None
    edits = {}
    for old, new in zip(before, after, strict=True):
        if old.tag == new.tag == "p" and not len(old) and not len(new) and old.text != new.text:
            if not old.get("id") or not new.text or "\n" in new.text:
                return None
            edits[old.get("id")] = new.text
            new.text = old.text
    if not edits or canonical(before) != canonical(after):
        return None

    return edits


def find_owners(
    svg: etree._Element,
    page: Path,
    slide: str,
    resource_root: Path,
    before: etree._Element,
    *,
    tags: tuple[str, ...],
    grouped_icon: bool = False,
) -> dict[str, etree._Element] | None:
    """The source element behind each top-level section object that one of `tags` wrote."""
    # Label anonymous leaves in a throwaway projection. The converter may split a
    # group, flatten lines or retain a drawing. Never match by text or paint order.
    leaves = {}
    temporary: set[str] = set()
    occupied = {e.get("id") for e in svg.iter()}
    for leaf in svg.iter(*(SVG + tag for tag in tags)):
        key = leaf.get("id")
        if not key:
            key = f"probe-{len(temporary)}"
            if key in occupied:
                return None
            temporary.add(key)
            leaf.set("id", key)
        leaves[key] = leaf
    try:
        projection = inspect_page(
            etree.tostring(svg, encoding="unicode"),
            slide_key=slide,
            svg_dir=page.parent,
            resource_root=resource_root,
        )
    except (ValueError, SyntaxError):
        return None
    finally:
        for label in temporary:
            del leaves[label].attrib["id"]
    if grouped_icon and not any(n.kind == "icon" and n.parent for n in projection.tree):
        return None
    section = parse(projection.section)
    # An element the converter keeps inside a drawing has a label there, but owns no object.
    targets = {o: leaves[o.get("id")] for o in section if o.get("id") in leaves and o.tag in _OWN}
    for element in section.iter():
        if element.get("id") in temporary:
            del element.attrib["id"]
    bind_ids(section, slide)
    if canonical(section) != canonical(before):
        return None
    return {o.attrib["id"]: leaf for o, leaf in targets.items()}


def edit_text(
    page: Path, slide: str, original: str, submitted: str, resource_root: Path
) -> str | None:
    """Keep the authored groups on icon pages. Mixed edits still need the section writer."""
    if "data-icon" not in original:
        return None
    before, after = parse(original), parse(submitted)
    bind_ids(before, slide)
    edits = _changes(before, after)
    if not edits:
        return None
    svg = parse(page.read_text(encoding="utf-8"))
    owners = find_owners(svg, page, slide, resource_root, before, tags=("text",), grouped_icon=True)
    if owners is None or not edits.keys() <= owners.keys():
        return None
    occupied = {e.get("id") for e in svg.iter()}
    old_text = {p.get("id"): p.text for p in before.findall("p")}
    for key, value in edits.items():
        leaf = owners[key]
        if len(leaf) or leaf.text != old_text[key] or (not leaf.get("id") and key in occupied):
            return None
        leaf.set("id", key)
        leaf.text = value
    result: str = etree.tostring(svg, encoding="unicode")
    # Recheck the actual persisted IDs and text. The converter measures the
    # changed text again, so its auto-sized box can legitimately change.
    rendered, _ = convert_page(result, svg_dir=page.parent, resource_root=resource_root)
    actual = parse(rendered)
    bind_ids(actual, slide)
    requested = parse(submitted)
    for old, new in zip(before, requested, strict=True):
        if old.text != new.text:
            match = next((p for p in actual.findall("p") if p.get("id") == old.get("id")), None)
            if match is not None:
                new.set("style", match.attrib["style"])
    if canonical(actual) != canonical(requested):
        raise SectionError("The SVG cannot preserve this text edit.")
    return result


def simple_title(page: Path, original: str, submitted: str) -> tuple[str, str, str] | None:
    """Only the compiler's explicit top-level title can own this single text delta."""
    before = parse(original)
    edits = _changes(before, parse(submitted))
    if not edits or edits.keys() != {"title"}:
        return None
    root = parse(page.read_text(encoding="utf-8"))
    titles = root.findall(SVG + "text[@id='title']")
    if len(titles) != 1 or len(titles[0]) or len(root.xpath("//*[@id='title']")) != 1:
        return None
    title = titles[0]
    # Only a plain start anchor keeps the same left edge when the run grows.
    # Reject uncertain positioning before planning, never after verification.
    for node in (root, title):
        if (
            node.get("text-anchor", "start") != "start"
            or "text-anchor" in node.get("style", "").lower()
            or "transform" in node.attrib
        ):
            return None
    old = title.text
    if not old or old != before.findtext("p[@id='title']"):
        return None
    # A leading marker can become paragraph metadata. The local writer only
    # owns literal, single-line words with ordinary spacing.
    text = edits["title"]
    if not text[0].isalnum() or text != " ".join(text.split()):
        return None
    if line_profile(old) != line_profile(text):
        return None
    title.text = edits["title"]
    return etree.tostring(root, encoding="unicode"), old, edits["title"]

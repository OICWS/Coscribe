"""Reverse a plain section text edit only when the SVG projection proves its owner."""

from pathlib import Path

from coscribe_pptx import convert_page, inspect_page
from coscribe_pptx._native_svg.svg_to_pptx.drawingml.utils import (
    detect_text_lang,
    is_cjk_char,
    text_has_rtl_characters,
    text_uses_rtl,
)
from coscribe_pptx.section_format import SectionError
from lxml import etree

from .object_ids import bind_ids


def _parse(xml: str) -> etree._Element:
    return etree.fromstring(xml.encode(), etree.XMLParser(resolve_entities=False, no_network=True))


def _canonical(root: etree._Element) -> bytes:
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
    if not edits or _canonical(before) != _canonical(after):
        return None

    return edits


def _owners(
    svg: etree._Element, page: Path, slide: str, resource_root: Path, before: etree._Element
) -> dict[str, etree._Element] | None:
    # Label anonymous leaves in a throwaway projection. The converter may split a
    # group, flatten lines or retain a drawing. Never match by text or paint order.
    leaves = {}
    temporary: set[str] = set()
    occupied = {e.get("id") for e in svg.iter()}
    for leaf in svg.iter("{http://www.w3.org/2000/svg}text"):
        if len(leaf):
            continue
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
    if not any(n.kind == "icon" and n.parent for n in projection.tree):
        return None
    section = _parse(projection.section)
    targets = {}
    for paragraph in section.findall("p"):
        label = paragraph.get("id")
        if label in leaves:
            targets[paragraph] = leaves[label]
            if label in temporary:
                del paragraph.attrib["id"]
    for label in temporary:
        del leaves[label].attrib["id"]
    bind_ids(section, slide)
    if _canonical(section) != _canonical(before):
        return None
    return {p.attrib["id"]: leaf for p, leaf in targets.items()}


def edit_text(
    page: Path, slide: str, original: str, submitted: str, resource_root: Path
) -> str | None:
    """Keep the authored groups on icon pages. Mixed edits still need the section writer."""
    if "data-icon" not in original:
        return None
    before, after = _parse(original), _parse(submitted)
    bind_ids(before, slide)
    edits = _changes(before, after)
    if not edits:
        return None
    svg = _parse(page.read_text(encoding="utf-8"))
    owners = _owners(svg, page, slide, resource_root, before)
    if owners is None or not edits.keys() <= owners.keys():
        return None
    occupied = {e.get("id") for e in svg.iter()}
    old_text = {p.get("id"): p.text for p in before.findall("p")}
    for key, value in edits.items():
        leaf = owners[key]
        if leaf.text != old_text[key] or (not leaf.get("id") and key in occupied):
            return None
        leaf.set("id", key)
        leaf.text = value
    result: str = etree.tostring(svg, encoding="unicode")
    # Recheck the actual persisted IDs and text. The converter measures the
    # changed text again, so its auto-sized box can legitimately change.
    rendered, _ = convert_page(result, svg_dir=page.parent, resource_root=resource_root)
    actual = _parse(rendered)
    bind_ids(actual, slide)
    requested = _parse(submitted)
    for old, new in zip(before, requested, strict=True):
        if old.text != new.text:
            match = next((p for p in actual.findall("p") if p.get("id") == old.get("id")), None)
            if match is not None:
                new.set("style", match.attrib["style"])
    if _canonical(actual) != _canonical(requested):
        raise SectionError("The SVG cannot preserve this text edit.")
    return result


def _title_profile(text: str) -> tuple[str, bool, bool, set[bool]]:
    # Match the converter's first-line baseline inputs. Even a space can bring
    # a second font into the ascent calculation without changing the language.
    slots = {is_cjk_char(char) for char in text}
    return detect_text_lang(text), text_uses_rtl(text), text_has_rtl_characters(text), slots


def simple_title(page: Path, original: str, submitted: str) -> tuple[str, str, str] | None:
    """Only the compiler's explicit top-level title can own this single text delta."""
    before = _parse(original)
    edits = _changes(before, _parse(submitted))
    if not edits or edits.keys() != {"title"}:
        return None
    root = _parse(page.read_text(encoding="utf-8"))
    titles = root.findall("{http://www.w3.org/2000/svg}text[@id='title']")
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
    if _title_profile(old) != _title_profile(text):
        return None
    title.text = edits["title"]
    return etree.tostring(root, encoding="unicode"), old, edits["title"]

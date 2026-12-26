"""Take slides out of a presentation together with everything that would keep them in the file.

The writer saves every part that something still refers to. A link on another slide or a custom
show would therefore carry a removed slide along, with all its text, where nobody sees it."""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from typing import Any

from lxml import etree
from pptx.opc.constants import RELATIONSHIP_TYPE as RT

from .xmlns import A_NS, P_NS, R_NS

_A = "{" + A_NS + "}"
_P = "{" + P_NS + "}"
_R = "{" + R_NS + "}"
_LINKS = (_A + "hlinkClick", _A + "hlinkHover", _A + "hlinkMouseOver")
_SHOW_ACTION = "ppaction://customshow?id="
_TITLES = ("{*}TitlesOfParts", "{*}HeadingPairs")


@dataclass
class Retired:
    """The parts that changed besides the presentation, and the objects that lost a link."""

    parts: list[Any] = field(default_factory=list)
    unlinked: list[tuple[Any, int]] = field(default_factory=list)


def _parser() -> Any:
    return etree.XMLParser(resolve_entities=False, no_network=True)


class _Root:
    """A part's XML, whether python-pptx keeps it as a tree or only as bytes."""

    def __init__(self, part: Any) -> None:
        self.part = part
        self.parsed = getattr(part, "_element", None)
        self.xml = etree.fromstring(part.blob, _parser()) if self.parsed is None else self.parsed

    def save(self) -> None:
        if self.parsed is None:
            self.part._blob = etree.tostring(
                self.xml, encoding="UTF-8", xml_declaration=True, standalone=True
            )


def _shape_id(node: Any) -> int | None:
    for holder in node.iterancestors():
        named = holder.find(f"./*/{_P}cNvPr") if isinstance(holder.tag, str) else None
        if named is not None and holder.tag != _P + "cSld":
            return int(named.get("id"))
    return None


def _drop_links(root: _Root, links: Iterable[Any], retired: Retired) -> None:
    for link in list(links):
        number = _shape_id(link)
        if number is not None and (root.part, number) not in retired.unlinked:
            retired.unlinked.append((root.part, number))
        link.getparent().remove(link)


def _pointing_at(part: Any, slides: set[Any]) -> dict[str, Any]:
    return {
        rid: rel.target_part
        for rid, rel in part.rels.items()
        if not rel.is_external and rel.target_part in slides
    }


def _users(root: Any, rids: Iterable[str]) -> Iterator[Any]:
    wanted = set(rids)
    for node in root.iter():
        if isinstance(node.tag, str) and any(
            name.startswith(_R) and value in wanted for name, value in node.attrib.items()
        ):
            yield node


def _check_removable(
    owners: list[tuple[_Root, dict[str, Any]]], kept: list[Any], ids: set[str]
) -> None:
    """Refuse before anything changes, so that a refused removal leaves the presentation whole."""
    for slide in kept:
        if any(zoom.get("sldId") in ids for zoom in slide._element.iter("{*}sldZmObj")):
            raise ValueError(
                "Another slide shows a zoom of this slide. Delete that zoom in PowerPoint first."
            )
    for root, rids in owners:
        for node in _users(root.xml, rids):
            if node.tag not in _LINKS:
                raise ValueError(
                    f"{root.part.partname} uses this slide in a way that can't be taken out "
                    f"({etree.QName(node).localname}). Remove that in PowerPoint first."
                )


def _drop_shows(presentation: Any, rids: set[str]) -> set[str]:
    """Take the slides out of the custom shows; the ids of the shows this left empty."""
    empty: set[str] = set()
    shows = presentation.find(_P + "custShowLst")
    for show in list(shows) if shows is not None else ():
        listed = show.find(_P + "sldLst")
        for entry in list(listed):
            if entry.get(_R + "id") in rids:
                listed.remove(entry)
        if not len(listed):
            empty.add(show.get("id"))
            shows.remove(show)
    if shows is not None and not len(shows):
        presentation.remove(shows)
    return empty


def _drop_show_uses(parts: Iterable[Any], shows: set[str], retired: Retired) -> None:
    actions = {_SHOW_ACTION + number for number in shows}
    for part in parts:
        if part.content_type.endswith("presProps+xml"):
            root = _Root(part)
            chosen = [n for n in root.xml.iter(_P + "custShow") if n.get("id") in shows]
            for node in chosen:
                node.tag = _P + "sldAll"
                node.attrib.clear()
        elif part.content_type.endswith("+xml") and b"customshow" in part.blob:
            root = _Root(part)
            chosen = [
                link
                for link in root.xml.iter(*_LINKS)
                if (link.get("action") or "").split("&")[0] in actions
            ]
            _drop_links(root, chosen, retired)
        else:
            continue
        if chosen:
            root.save()
            retired.parts.append(part)


def _forget_titles(parts: Iterable[Any], retired: Retired) -> None:
    """The document properties list every slide's title. PowerPoint writes them again."""
    for part in parts:
        if part.content_type.endswith("extended-properties+xml"):
            root = _Root(part)
            found = [node for name in _TITLES for node in root.xml.findall(name)]
            for node in found:
                root.xml.remove(node)
            if found:
                root.save()
                retired.parts.append(part)


def remove_slides(prs: Any, positions: Iterable[int]) -> Retired:
    """Remove the slides at these positions (from 0) in place, with the links, custom shows and
    sections that name them. Raises ValueError, with nothing changed, where another slide uses
    one in a way that can't be taken out."""
    presentation = prs.part._element
    order = presentation.sldIdLst
    retired = Retired()
    entries = [list(order)[i] for i in sorted(set(positions))] if order is not None else []
    if not entries:
        return retired
    slides = {prs.part.related_part(entry.rId) for entry in entries}
    ids = {str(entry.id) for entry in entries}
    # A slide's notes page refers back to it and goes with it.
    gone = slides | {
        rel.target_part
        for slide in slides
        for rel in slide.rels.values()
        if not rel.is_external and rel.reltype == RT.NOTES_SLIDE
    }
    parts = [part for part in prs.part.package.iter_parts() if part not in gone]
    others = [part for part in parts if part is not prs.part]
    owners = [(_Root(part), found) for part in others if (found := _pointing_at(part, slides))]
    kept = [part for part in others if part.content_type.endswith("presentationml.slide+xml")]
    _check_removable(owners, kept, ids)

    for root, rids in owners:
        _drop_links(root, _users(root.xml, rids), retired)
        root.save()
        for rid in rids:
            root.part.rels.pop(rid)
        retired.parts.append(root.part)
    listed = set(_pointing_at(prs.part, slides))
    empty = _drop_shows(presentation, listed)
    if empty:
        _drop_show_uses(others, empty, retired)
    for section in presentation.iter("{*}sectionLst"):
        for entry in list(section.iter("{*}sldId")):
            if entry.get("id") in ids:
                entry.getparent().remove(entry)
    for entry in entries:
        order.remove(entry)
    for rid in listed:
        prs.part.rels.pop(rid)
    _forget_titles(others, retired)
    retired.parts = list(dict.fromkeys(retired.parts))
    return retired


def forget_last_save(prs: Any) -> None:
    """Drop what the file says about the slides it was last saved with: their titles, and the
    small picture of the first one."""
    package = prs.part.package
    _forget_titles(package.iter_parts(), Retired())
    for rid, rel in list(package._rels.items()):
        if rel.reltype == RT.THUMBNAIL:
            package._rels.pop(rid)

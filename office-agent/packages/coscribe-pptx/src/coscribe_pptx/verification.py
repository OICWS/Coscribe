"""Compare PPTX fields against the requested edit before returning or publishing bytes."""

from __future__ import annotations

from io import BytesIO
from typing import Any
from zipfile import ZipFile

from lxml import etree

_P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_MODIFIED = "modified docProps/core.xml"
_FILL = {_A + tag for tag in ("solidFill", "noFill", "gradFill", "blipFill", "pattFill", "grpFill")}


class VerificationError(ValueError):
    """A package change that prevents publication of the edited deck."""


def _xml(node: Any) -> bytes:
    # Ignore the XML declaration and attribute order, but retain text whitespace.
    return bytes(etree.tostring(node, method="c14n", with_tail=False))


def _take(node: Any) -> bytes:
    value = _xml(node)
    node.getparent().remove(node)
    return value


def _shape_fields(shape: Any, at: str, fields: dict[str, Any]) -> None:
    text = shape.find(_P + "txBody")
    if text is not None:
        fields["text " + at] = _take(text)
    for row, tr in enumerate(shape.iterfind(f".//{_A}tbl/{_A}tr")):
        for col, cell in enumerate(tr.iterfind(_A + "tc")):
            body = cell.find(_A + "txBody")
            if body is not None:
                fields[f"cell {at} row {row} col {col}"] = _take(body)

    props = shape.find(_P + "spPr")
    if props is None:
        props = shape.find(_P + "grpSpPr")
    transform = shape.find(_P + "xfrm")
    if props is not None:
        transform = props.find(_A + "xfrm")
        for child in list(props):
            if child.tag in _FILL:
                fields["fill " + at] = _take(child)
    if transform is not None:
        if "rot" in transform.attrib:
            fields["rotation " + at] = transform.attrib.pop("rot")
        for tag, names in (("off", ("left", "top")), ("ext", ("width", "height"))):
            pair = transform.find(_A + tag)
            if pair is not None:
                for attr, field in zip(
                    ("x", "y") if tag == "off" else ("cx", "cy"), names, strict=True
                ):
                    if attr in pair.attrib:
                        fields[f"{field} {at}"] = pair.attrib.pop(attr)
                if not pair.attrib and not len(pair):
                    transform.remove(pair)
        if not transform.attrib and not len(transform):
            transform.getparent().remove(transform)


def _fields(name: str, data: bytes | None, number: int | None, whole: set[str]) -> dict[str, Any]:
    if data is None:
        return {}
    if not name.endswith((".xml", ".rels")):
        return {name: data}
    try:
        root = etree.fromstring(data, etree.XMLParser(resolve_entities=False, no_network=True))
    except etree.XMLSyntaxError as exc:
        raise VerificationError(f"PowerPoint save refused, invalid XML in {name}") from exc
    fields: dict[str, Any] = {}
    if name == "docProps/core.xml":
        modified = root.find("{http://purl.org/dc/terms/}modified")
        if modified is not None:
            fields[_MODIFIED] = modified.text
            modified.text = None
    elif name.endswith(".rels") or name == "[Content_Types].xml":
        # OPC relationships and type declarations are unordered.
        root[:] = sorted(root, key=_xml)
    elif number is not None:
        # Remove only the fields we compare separately. The remainder protects
        # stacking order, animations, links, formatting and unknown extensions.
        seen: set[str] = set()
        for tree in reversed(list(root.iter(_P + "spTree", _P + "grpSp"))):
            for shape in list(tree):
                identity = shape.find(f"./*/{_P}cNvPr")
                if identity is None:
                    continue
                at = f"slide {number} shape {identity.get('id')}"
                if at in seen:
                    raise VerificationError(f"Ambiguous shape ID at {at}")
                seen.add(at)
                if at in whole:
                    fields[at] = _take(shape)
                else:
                    _shape_fields(shape, at, fields)
    fields[name] = _xml(root)
    return fields


class EditScope:
    """The tool binds field names to stable IDs before the writer runs."""

    def __init__(self, presentation: Any) -> None:
        refs = presentation._element.sldIdLst
        self.slides = {
            str(presentation.part.related_slide(ref.rId).part.partname).lstrip("/"): number
            for number, ref in enumerate(refs if refs is not None else (), 1)
        }
        self.requested: set[str] = set()
        self.whole: set[str] = set()
        self.picture_parts: set[str] = set()

    def request(self, slide: int, shape: int, field: str) -> None:
        at = f"slide {slide} shape {shape}"
        if field in ("picture", "delete"):
            self.whole.add(at)
            self.requested.add(at)
        else:
            self.requested.add(f"{field} {at}")

    def text(self, slide: int, shape: int, address: tuple[int, int] | None) -> None:
        if address is None:
            self.request(slide, shape, "text")
        else:
            self.cell(slide, shape, *address)

    def cell(self, slide: int, shape: int, row: int, col: int) -> None:
        self.requested.add(f"cell slide {slide} shape {shape} row {row} col {col}")

    def verify(
        self, original: bytes, candidate: bytes, planned: dict[str, bytes]
    ) -> dict[str, list[str]]:
        """Compare actual fields. A requested field must also match its pre-save value."""
        requested, allowed, collateral = set[str](), set[str](), set[str]()
        with ZipFile(BytesIO(original)) as before, ZipFile(BytesIO(candidate)) as after:
            for archive in (before, after):
                if len(archive.namelist()) != len(set(archive.namelist())):
                    raise VerificationError("PowerPoint save refused: duplicate package member")
            for name in before.NameToInfo.keys() | after.NameToInfo.keys() | planned.keys():
                old = before.read(name) if name in before.NameToInfo else None
                new = after.read(name) if name in after.NameToInfo else None
                expected = planned.get(name, old)
                if old == new == expected:
                    continue
                number = self.slides.get(name)
                prior = _fields(name, old, number, self.whole)
                saved = _fields(name, new, number, self.whole)
                intent = saved if expected == new else _fields(name, expected, number, self.whole)
                for key in prior.keys() | saved.keys() | intent.keys():
                    if key == _MODIFIED:
                        if prior.get(key) != saved.get(key):
                            allowed.add(key)
                    elif intent.get(key) != saved.get(key):
                        collateral.add(key)
                    elif prior.get(key) != saved.get(key):
                        if key in self.requested:
                            requested.add(key)
                        elif key in self.picture_parts:
                            allowed.add(key)
                        else:
                            collateral.add(key)
        if collateral:
            raise VerificationError(
                "PowerPoint save refused, collateral changes: " + ", ".join(sorted(collateral))
            )
        return {
            "requested": sorted(requested),
            "allowed_consequences": sorted(allowed),
            "collateral": [],
        }

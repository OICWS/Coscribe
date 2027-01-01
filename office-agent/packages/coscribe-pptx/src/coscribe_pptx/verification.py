"""Compare PPTX fields against the requested edit before returning or publishing bytes."""

from __future__ import annotations

import posixpath
from collections import Counter
from collections.abc import Collection, Iterable, Mapping
from copy import deepcopy
from dataclasses import dataclass
from io import BytesIO
from typing import Any
from zipfile import ZipFile

from lxml import etree

from .references import Removed
from .transitions import find_transition
from .xmlns import A14_NS, MC_NS, P14_NS, P15_NS, P159_NS, R_NS

_P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_SPACE = "{http://www.w3.org/XML/1998/namespace}space"
_TYPES = "[Content_Types].xml"
_MODIFIED = "modified docProps/core.xml"
_GLUE = (_A + "stCxn", _A + "endCxn")
_LINKS = {_A + "hlinkClick", _A + "hlinkMouseOver"}
_PARTS = {
    _A + "prstGeom": "geometry",
    _A + "custGeom": "geometry",
    _A + "ln": "line",
    _A + "effectLst": "effect",
}
# Where a picture keeps the SVG that PowerPoint shows instead of the embedded raster.
SVG_EXTENSION = "{96DAC541-7B7A-43D3-8B79-37D633B846F1}"
_FILL = {_A + tag for tag in ("solidFill", "noFill", "gradFill", "blipFill", "pattFill", "grpFill")}


class VerificationError(ValueError):
    """A package change that prevents publication of the edited deck."""


class _AmbiguousShape(VerificationError):
    """The slide cannot be decomposed into individually addressable fields."""


@dataclass
class Comparison:
    """Field locations only. A scope match does not establish content correctness."""

    requested: list[str]
    allowed: list[str]
    collateral: list[str]
    unchanged: list[str]
    unverified: list[str]
    # The scorer counts unchanged protected fields too, grouped by source part.
    protected: dict[str, str]


def _xml(node: Any) -> bytes:
    # Ignore the XML declaration and attribute order, but retain text whitespace.
    try:
        return bytes(etree.tostring(node, method="c14n", with_tail=False))
    except etree.C14NError:
        # SharePoint names the namespaces of its properties by a bare GUID, which is a relative
        # address and has no canonical form.
        return repr(_plain(node)).encode()


def _plain(node: Any) -> tuple[Any, ...]:
    children = [(_plain(child), child.tail) for child in node if isinstance(child.tag, str)]
    return node.tag, sorted(node.attrib.items()), node.text, children


def _parse(name: str, data: bytes) -> Any:
    try:
        root = etree.fromstring(data, etree.XMLParser(resolve_entities=False, no_network=True))
    except etree.XMLSyntaxError as exc:
        raise VerificationError(f"PowerPoint save refused, invalid XML in {name}") from exc
    # Custom XML can hold prose, where a space between two elements is content.
    if not name.startswith("customXml/"):
        _drop_layout(root)
    return root


def _drop_layout(root: Any) -> None:
    """Writers indent or join XML elements as they like. A space somebody typed is the text of
    an element without children, so it stays."""
    for node in root.iter():
        if node.get(_SPACE) == "preserve":
            continue
        if len(node) and not (node.text or "").strip():
            node.text = None
        for child in node:
            if not (child.tail or "").strip():
                child.tail = None


def _links(name: str, root: Any) -> list[bytes]:
    """A part names its neighbours relative to itself or from the root, in any order."""
    folder = posixpath.dirname(posixpath.dirname("/" + name))
    for link in root:
        if link.get("TargetMode", "Internal") == "Internal":
            link.attrib.pop("TargetMode", None)
            link.set("Target", posixpath.normpath(posixpath.join(folder, link.get("Target", ""))))
    return sorted(_xml(link) for link in root)


def _declared(
    name: str, data: bytes | None, original: bytes | None, parts: Collection[str]
) -> dict[str, Any]:
    """The type each part resolves to. A declaration that no part uses says nothing, so only
    one that the original did not have counts."""
    if data is None:
        return {}
    root = _parse(name, data)
    known = {_xml(node) for node in _parse(name, original)} if original is not None else set()
    exact = {n.get("PartName", "").lower(): n for n in root if n.get("PartName")}
    by_extension = {n.get("Extension", "").lower(): n for n in root if n.get("Extension")}
    types, used = {}, set()
    for part in parts:
        node = exact.get(f"/{part}".lower())
        if node is None:
            node = by_extension.get(part.rpartition(".")[2].lower())
        if node is not None:
            types[part] = node.get("ContentType")
            used.add(node)
    return {name: (types, {_xml(node) for node in root if node not in used} - known)}


def _take(node: Any) -> bytes:
    value = _xml(node)
    node.getparent().remove(node)
    return value


def _drop_empty_looks(root: Any) -> None:
    for look in list(root.iter(_A + "rPr")):
        if not len(look) and not look.attrib:
            look.getparent().remove(look)


def _carried(body: Any) -> tuple[Any, ...]:
    """What a change of words has to carry along: links with their tooltips, fields and
    equations, in order. One link over several runs is one link."""
    found: list[Any] = []
    for node in body.iter():
        if not isinstance(node.tag, str):
            continue
        if node.tag in _LINKS or etree.QName(node).localname in ("oMath", "oMathPara"):
            item: Any = _xml(node)
        elif node.tag == _A + "fld":
            item = (node.get("type"), node.get("id"))
        else:
            continue
        if not found or found[-1] != item:
            found.append(item)
    return tuple(found)


def _formatted_carriers(body: Any) -> tuple[Any, ...]:
    """Formatting can split a run, but each character must keep all its link actions."""
    if not any(node.tag in _LINKS for node in body.iter()):
        return _carried(body)
    # Keep the original text intact for the format comparison. Compare fields,
    # equations and links outside ordinary runs with the usual protection.
    other = deepcopy(body)
    spans: list[tuple[int, int, int, tuple[bytes, ...]]] = []
    for line, paragraph in enumerate(other.iterfind(_A + "p")):
        start = 0
        for run in paragraph:
            words = run.findtext(_A + "t") if run.tag == _A + "r" else None
            if not words:
                # A field, break or empty run retains its own actions.
                if run.tag not in (_A + "pPr", _A + "endParaRPr"):
                    start += 1
                continue
            end = start + len(words)
            properties = run.findall(f"{_A}rPr/*")
            actions = tuple(_take(child) for child in properties if child.tag in _LINKS)
            if actions:
                if spans and spans[-1][0] == line and spans[-1][2:] == (start, actions):
                    start = spans.pop()[1]
                spans.append((line, start, end, actions))
            start = end
    return _carried(other), tuple(spans)


def _text_fields(text: Any, at: str, fields: dict[str, Any], asked: set[str]) -> None:
    if f"text_color {at}" in asked:
        looks = [
            look for tag in ("r", "br", "fld") for look in text.iterfind(f"{_A}p/{_A}{tag}/{_A}rPr")
        ]
        fills = [(look, child) for look in looks for child in look if child.tag in _FILL]
        fields[f"text_color {at}"] = [_take(child) for _, child in fills]
        _drop_empty_looks(text)
    if f"paragraph_end_color {at}" in asked:
        fields[f"paragraph_end_color {at}"] = [
            _take(child)
            for end in text.iterfind(f"{_A}p/{_A}endParaRPr")
            for child in list(end)
            if child.tag in _FILL
        ]
    if f"text_format {at}" in asked:
        fields[f"words {at}"] = [
            [node.text for node in line.iter(_A + "t")] for line in text.iterfind(_A + "p")
        ]
        fields[f"links {at}"] = _formatted_carriers(text)
        fields[f"text_format {at}"] = _take(text)
        return
    if f"text {at}" in asked:
        fields[f"links {at}"] = _carried(text)
    fields["text " + at] = _take(text)


def _style_fields(shape: Any, at: str, fields: dict[str, Any], asked: set[str]) -> None:
    """A style is one reference each for line, fill, effect and font. Without a style, or with
    index 0, the shape draws nothing of its own accord."""
    style = shape.find(_P + "style")
    names = {"lnRef": "line", "fillRef": "fill", "effectRef": "effect", "fontRef": "text_format"}
    if not any(f"{field} {at}" in asked for field in names.values()):
        return
    for tag, field in names.items():
        node = style.find(_A + tag) if style is not None else None
        # An unused font reference can still give the text its colour.
        drawn = node is not None and (
            node.get("idx") not in ("0", "none") or (tag == "fontRef" and len(node))
        )
        if drawn:
            fields[f"{field} {at}"] = [fields.get(f"{field} {at}"), _xml(node)]
    if style is not None:
        shape.remove(style)


def _shape_fields(shape: Any, at: str, fields: dict[str, Any], asked: set[str]) -> None:
    if f"name {at}" in asked:
        fields[f"name {at}"] = shape.find(f"./*/{_P}cNvPr").attrib.pop("name", None)
    if f"connection {at}" in asked:
        glue = shape.findall(f"{_P}nvCxnSpPr/{_P}cNvCxnSpPr/*")
        fields[f"connection {at}"] = [_take(end) for end in glue if end.tag in _GLUE]
    if f"link {at}" in asked:
        links = [node for node in shape.iter() if node.tag in _LINKS]
        fields[f"link {at}"] = [_take(node) for node in links]
        _drop_empty_looks(shape)
    if f"image {at}" in asked:
        blip = shape.find(f"{_P}blipFill/{_A}blip")
        if blip is not None:
            fields[f"image {at}"] = [
                blip.attrib.pop(f"{{{R_NS}}}embed", None),
                *(_take(ext) for ext in blip.xpath("./*/*[@uri=$uri]", uri=SVG_EXTENSION)),
            ]
            for extensions in blip.findall(_A + "extLst"):
                if not len(extensions):
                    blip.remove(extensions)
    if f"crop {at}" in asked:
        for crop in shape.findall(f"{_P}blipFill/{_A}srcRect"):
            fields[f"crop {at}"] = _take(crop)
    text = shape.find(_P + "txBody")
    if text is not None:
        _text_fields(text, at, fields, asked)
    for row, tr in enumerate(shape.iterfind(f".//{_A}tbl/{_A}tr")):
        for col, cell in enumerate(tr.iterfind(_A + "tc")):
            body = cell.find(_A + "txBody")
            key = f"cell_fill {at} row {row} col {col}"
            props = cell.find(_A + "tcPr")
            if key in asked and props is not None:
                fields[key] = [_take(child) for child in list(props) if child.tag in _FILL]
                if not len(props) and not props.attrib:
                    cell.remove(props)
            if body is not None:
                key = f"cell {at} row {row} col {col}"
                if key in asked:
                    fields[f"links {key}"] = _carried(body)
                fields[key] = _take(body)

    props = shape.find(_P + "spPr")
    if props is None:
        props = shape.find(_P + "grpSpPr")
    transform = shape.find(_P + "xfrm")
    if props is not None:
        transform = props.find(_A + "xfrm")
        for child in list(props):
            if child.tag in _FILL:
                fields["fill " + at] = _take(child)
                continue
            field = _PARTS.get(child.tag)
            if field is not None and f"{field} {at}" in asked:
                fields[f"{field} {at}"] = _take(child)
    if transform is not None:
        if "rot" in transform.attrib:
            fields["rotation " + at] = transform.attrib.pop("rot")
        if f"members {at}" in asked:
            # The coordinates a group gives its members. They follow its frame.
            inner = [transform.find(_A + tag) for tag in ("chOff", "chExt")]
            fields[f"members {at}"] = [_take(node) for node in inner if node is not None]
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
    _style_fields(shape, at, fields, asked)


_SLIDE_NAMES = {"slide sections": "{*}sectionLst", "custom shows": _P + "custShowLst"}


def _fields(
    name: str,
    data: bytes | None,
    number: int | None,
    whole: set[str],
    asked: set[str],
    *,
    shapes: set[str] | None = None,
) -> dict[str, Any]:
    if data is None:
        return {}
    if not name.endswith((".xml", ".rels")):
        return {name: data}
    root = _parse(name, data)
    fields: dict[str, Any] = {}
    if name == "docProps/core.xml":
        modified = root.find("{http://purl.org/dc/terms/}modified")
        if modified is not None:
            fields[_MODIFIED] = modified.text
            modified.text = None
    elif name.endswith(".rels"):
        return {name: _links(name, root)}
    elif name == "ppt/presentation.xml" and "slide list" in whole:
        order = root.find(_P + "sldIdLst")
        if order is not None:
            fields["slide list"] = _take(order)
        for at, tag in _SLIDE_NAMES.items():
            if at in whole and (listed := next(root.iter(tag), None)) is not None:
                fields[at] = _take(listed)
    elif number is not None:
        at = f"transition slide {number}"
        if at in whole and (found := find_transition(root)) is not None:
            holder, transition = found
            # A change of the effect is no change of when the slide goes on or how it sounds.
            sound = transition.find(_P + "sndAc")
            fields[f"slide advance slide {number}"] = (
                transition.get("advClick", "1") not in ("0", "false"),
                transition.get("advTm"),
                _xml(sound) if sound is not None else None,
            )
            fields[at] = _take(holder)
        elif at in whole:
            fields[f"slide advance slide {number}"] = (True, None, None)
        at = f"timing slide {number}"
        if at in whole and (timing := root.find(_P + "timing")) is not None:
            fields[at] = _take(timing)
        compat = f"transition markup slide {number}"
        if compat in whole:
            # Markup compatibility for transitions lives at the slide root.
            # Normalize only transition prefixes, retaining other extensions.
            prefixes = {"p14": P14_NS, "p15": P15_NS, "p159": P159_NS}
            tokens = root.attrib.pop(f"{{{MC_NS}}}Ignorable", "").split()
            fields[compat] = tuple(t for t in tokens if t in prefixes)
            others = [t for t in tokens if t not in prefixes]
            if others:
                root.set(f"{{{MC_NS}}}Ignorable", " ".join(others))
            etree.cleanup_namespaces(
                root,
                top_nsmap={"mc": MC_NS, **prefixes},
                keep_ns_prefixes=[*root.nsmap, "mc", *prefixes],
            )
        compat = f"formula markup slide {number}"
        if compat in whole:
            # Adding a14 to the slide root would otherwise change every descendant's
            # canonical bytes, including text on unrelated shapes.
            fields[compat] = root.attrib.pop(f"{{{MC_NS}}}Ignorable", "")
            etree.cleanup_namespaces(
                root,
                top_nsmap={"a14": A14_NS, "mc": MC_NS},
                keep_ns_prefixes=[*root.nsmap, "a14", "mc"],
            )
        # Remove only the fields we compare separately. The remainder protects
        # stacking order, animations, links, formatting and unknown extensions.
        seen: set[str] = set()

        def extract(tree: Any) -> None:
            for shape in list(tree):
                identity = shape.find(f"./*/{_P}cNvPr")
                if identity is None:
                    continue
                at = f"slide {number} shape {identity.get('id')}"
                if at in seen:
                    raise _AmbiguousShape(f"Ambiguous shape ID at {at}")
                seen.add(at)
                if at in whole:
                    fields[at] = _take(shape)
                else:
                    if shape.tag == _P + "grpSp":
                        extract(shape)
                    _shape_fields(shape, at, fields, asked)

        for tree in root.iter(_P + "spTree"):
            extract(tree)
        if shapes is not None:
            shapes.update(seen)
    fields[name] = _xml(root)
    return fields


def _read(
    name: str,
    data: bytes | None,
    number: int | None,
    whole: set[str],
    asked: set[str],
    original: bytes | None,
    parts: Collection[str],
    shapes: set[str] | None = None,
) -> dict[str, Any]:
    if name == _TYPES:
        return _declared(name, data, original, parts)
    return _fields(name, data, number, whole, asked, shapes=shapes)


def _slide_parts(presentation: Any) -> list[tuple[int, str]]:
    # Presentation.slides renames parts in memory. Resolve the saved relationships.
    refs = presentation._element.sldIdLst
    return [
        (ref.id, str(presentation.part.related_slide(ref.rId).part.partname).lstrip("/"))
        for ref in (refs if refs is not None else ())
    ]


def _unique_parts(parts: list[tuple[int, str]]) -> dict[int, str]:
    ids = Counter(sid for sid, _ in parts)
    names = Counter(name for _, name in parts)
    return {sid: name for sid, name in parts if ids[sid] == names[name] == 1}


class EditScope:
    """The tool binds field names to stable IDs before the writer runs."""

    def __init__(self, presentation: Any) -> None:
        self._parts = _slide_parts(presentation)
        self.slides = {name: n for n, (_, name) in enumerate(self._parts, 1)}
        self.requested: set[str] = set()
        self.whole: set[str] = set()
        self.consequences: set[str] = set()
        self.link_targets: dict[str, str] = {}

    def on_current_slide(self, presentation: Any, source: int, target: int) -> EditScope:
        """Keep the approved field addresses, keyed by the live slide member.

        Only a single-slide projection uses this scope. Never let the slide
        occupying the former position inherit the original permissions.
        """
        current = EditScope(presentation)
        old, saved = self._parts[source], current._parts[target]
        if (
            old[0] != saved[0]
            or _unique_parts(self._parts).get(old[0]) != old[1]
            or _unique_parts(current._parts).get(saved[0]) != saved[1]
        ):
            raise VerificationError("PowerPoint save refused, different slide identity.")
        current.slides = {saved[1]: source + 1}
        current.requested = self.requested.copy()
        current.whole = self.whole.copy()
        current.consequences = self.consequences.copy()
        current.link_targets = self.link_targets.copy()
        return current

    def slide_list(self) -> None:
        self.whole.add("slide list")
        self.requested.add("slide list")

    def slide_names(self) -> None:
        """A removed slide leaves the sections and custom shows that listed it."""
        self.whole.update(_SLIDE_NAMES)
        self.consequences.update(_SLIDE_NAMES)

    def unlinks(self, slide: int, shape: int) -> None:
        """An object that opened a removed slide opens nothing now."""
        at = f"slide {slide} shape {shape}"
        self.whole.add(at)
        self.consequences.add(at)

    def slide_field(self, slide: int, field: str) -> None:
        at = f"{field} slide {slide}"
        self.whole.add(at)
        self.requested.add(at)
        if field == "transition":
            compat = f"transition markup slide {slide}"
            self.whole.add(compat)
            self.consequences.add(compat)

    def formula(self, slide: int, shape: int) -> None:
        self.request(slide, shape, "shape")
        compat = f"formula markup slide {slide}"
        self.whole.add(compat)
        self.consequences.add(compat)

    def link(self, slide: int, shape: int, relationships: str) -> None:
        self.request(slide, shape, "link")
        self.link_targets[relationships] = f"link slide {slide} shape {shape}"

    def request(self, slide: int, shape: int, field: str) -> None:
        at = f"slide {slide} shape {shape}"
        if field in ("picture", "delete", "shape"):
            self.whole.add(at)
            self.requested.add(at)
        else:
            self.requested.add(f"{field} {at}")

    def text(self, slide: int, shape: int, address: tuple[int, int] | None) -> None:
        if address is None:
            self.request(slide, shape, "text")
        else:
            self.cell(slide, shape, *address)

    def removes(self, slide: int, removed: Removed) -> None:
        """What a deleted shape took with it: the glue of its connectors and its animations."""
        for connector in removed.connectors:
            self.consequences.add(f"connection slide {slide} shape {connector}")
        if removed.animations:
            self.whole.add(f"timing slide {slide}")
            self.consequences.add(f"timing slide {slide}")

    def frames(self, slide: int, shape: int) -> None:
        """Moving or resizing an object that had its frame from the layout writes all of it."""
        at = f"slide {slide} shape {shape}"
        self.consequences.update(f"{edge} {at}" for edge in ("left", "top", "width", "height"))

    def drops_links(self, slide: int, shape: int, address: tuple[int, int] | None = None) -> None:
        """The words that carried a link, field or equation were taken away on request."""
        at = f"slide {slide} shape {shape}"
        if address is not None:
            at = f"cell {at} row {address[0]} col {address[1]}"
        self.consequences.add(f"links {at}")

    def cell_fill(self, slide: int, shape: int, row: int, col: int) -> None:
        self.requested.add(f"cell_fill slide {slide} shape {shape} row {row} col {col}")

    def cell(self, slide: int, shape: int, row: int, col: int) -> None:
        self.requested.add(f"cell slide {slide} shape {shape} row {row} col {col}")

    def compare(
        self,
        original: bytes,
        candidate: bytes,
        *,
        planned: Mapping[str, bytes | None] | None = None,
    ) -> Comparison:
        """Compare two packages. Only a writer has an independent pre-save plan."""
        requested, allowed, collateral = set[str](), set[str](), set[str]()
        unchanged: set[str] = set()
        unverified: set[str] = set()
        protected: dict[str, str] = {}
        saved_shapes: set[str] = set()
        ambiguous_slides: set[int | None] = set()
        with ZipFile(BytesIO(original)) as before, ZipFile(BytesIO(candidate)) as after:
            for archive in (before, after):
                if len(archive.namelist()) != len(set(archive.namelist())):
                    raise VerificationError("PowerPoint save refused: duplicate package member")
            present, kept = (
                # Folder entries hold nothing. Some writers add them and others don't.
                {i.filename for i in archive.infolist() if i.file_size or not i.is_dir()}
                for archive in (before, after)
            )
            # An added or lost part is reported under its own name, not again under its type.
            both = present & kept
            names = present | kept | (planned or {}).keys()
            matched: dict[str, str] = {}
            if planned is None:
                from pptx import Presentation

                original_parts = _unique_parts(self._parts)
                candidate_parts = _slide_parts(Presentation(BytesIO(candidate)))
                saved_parts = _unique_parts(candidate_parts)
                matched = {
                    part: saved_parts[sid]
                    for sid, part in original_parts.items()
                    if sid in saved_parts
                }
                # Compare unmatched parts as whole XML. A replacement at the
                # same package path cannot inherit the original slide's scope.
                for part in self.slides.keys() - matched.keys():
                    unverified.add(f"Missing or ambiguous slide: {part}")
                # An inserted slide can occupy the former path of a moved slide.
                # Keep that addition visible separately from the matched pair.
                added = {part for _, part in candidate_parts} - set(matched.values())
                for part in added.intersection(matched):
                    location = f"added slide {part}"
                    protected[location] = part
                    collateral.add(location)
                names -= set(matched.values()) - before.NameToInfo.keys()
            for name in names:
                old = before.read(name) if name in before.NameToInfo else None
                saved_name = matched.get(name, name)
                new = after.read(saved_name) if saved_name in after.NameToInfo else None
                expected = planned.get(name, old) if planned is not None else None
                if planned is not None and old == new == expected:
                    continue
                number = self.slides.get(name) if planned is not None or name in matched else None
                if planned is not None and name in self.consequences:
                    # Removed slides include all their fields, unlike edits of surviving slides.
                    number = None
                named = self.requested | self.consequences
                try:
                    prior = _read(name, old, number, self.whole, named, old, both)
                    saved = _read(name, new, number, self.whole, named, old, both, saved_shapes)
                except _AmbiguousShape as exc:
                    if planned is not None:
                        raise
                    ambiguous_slides.add(number)
                    unverified.add(str(exc))
                    continue
                intent = None
                if planned is not None:
                    intent = (
                        saved
                        if expected == new
                        else _read(name, expected, number, self.whole, named, old, both)
                    )
                    if name == _TYPES and _declared(name, expected, old, kept) != _declared(
                        name, new, old, kept
                    ):
                        intent = {}
                for key in prior.keys() | saved.keys() | (intent or {}).keys():
                    changed = prior.get(key) != saved.get(key)
                    if key == _MODIFIED:
                        if changed:
                            allowed.add(key)
                        continue
                    if planned is None and key not in self.requested:
                        protected[key] = name
                    if intent is not None and intent.get(key) != saved.get(key):
                        collateral.add(key)
                    elif key in self.requested:
                        (requested if changed else unchanged).add(key)
                    elif changed and intent is not None and key in self.consequences:
                        allowed.add(key)
                    elif changed:
                        collateral.add(key)
        # Retargeting a link can reuse the same r:id, leaving its shape XML unchanged.
        for rels, target in self.link_targets.items():
            if rels in allowed:
                requested.add(target)
                unchanged.discard(target)
        if planned is None:
            # Implicit rotation, inherited fill and geometry can have no XML
            # field in either file. Only a surviving shape can retain a default.
            for key in self.requested - requested - unchanged:
                at = key.partition(" ")[2]
                if at in saved_shapes:
                    unchanged.add(key)
                elif not any(at.startswith(f"slide {i} ") for i in ambiguous_slides):
                    unverified.add(f"Missing target: {key}")
        return Comparison(
            requested=sorted(requested),
            allowed=sorted(allowed),
            collateral=sorted(collateral),
            unchanged=sorted(unchanged),
            unverified=sorted(unverified),
            protected=protected,
        )

    def verify(
        self, original: bytes, candidate: bytes, planned: Mapping[str, bytes | None]
    ) -> dict[str, list[str]]:
        """Refuse unexpected changes and missing planned edits before publication."""
        result = self.compare(original, candidate, planned=planned)
        if result.collateral:
            raise VerificationError(
                "PowerPoint save refused, collateral changes: " + ", ".join(result.collateral)
            )
        return {
            "requested": result.requested,
            "allowed_consequences": result.allowed,
            "collateral": [],
        }


@dataclass(frozen=True)
class Target:
    """A field of a shape in the original file. Table coordinates are zero-based."""

    slide_id: int
    shape_id: int
    field: str
    row: int | None = None
    col: int | None = None

    def __post_init__(self) -> None:
        if type(self.slide_id) is not int or type(self.shape_id) is not int:
            raise ValueError("Expected integer slide and shape IDs")
        if self.field == "cell":
            if any(type(n) is not int or n < 0 for n in (self.row, self.col)):
                raise ValueError("Expected a non-negative row and column")
        elif (
            self.row is not None
            or self.col is not None
            or self.field not in ("text", "left", "top", "width", "height", "rotation", "fill")
        ):
            raise ValueError("Unknown PowerPoint target field or unexpected coordinates")


def compare(original: bytes, candidate: bytes, targets: Iterable[Target] = ()) -> Comparison:
    """Check declared targets against the original deck without authorizing a save."""
    from pptx import Presentation

    prs: Any = Presentation(BytesIO(original))
    scope = EditScope(prs)
    slides: dict[int, list[Any]] = {}
    refs = prs._element.sldIdLst
    for ref in refs if refs is not None else ():
        slides.setdefault(ref.id, []).append(prs.part.related_slide(ref.rId))
    owners = Counter(s.part for group in slides.values() for s in group)
    unverified: set[str] = set()
    for target in targets:
        at = f"{target.field} slide ID {target.slide_id} shape {target.shape_id}"
        matches = slides.get(target.slide_id, [])
        if len(matches) != 1 or owners[matches[0].part] != 1:
            unverified.add(f"Missing or ambiguous slide: {at}")
            continue
        slide = matches[0]
        part = str(slide.part.partname).lstrip("/")
        shapes = slide._element.xpath(f".//p:cNvPr[@id='{target.shape_id}']/../..")
        if len(shapes) != 1 or shapes[0].tag == _P + "spTree":
            unverified.add(f"Missing or ambiguous shape: {at}")
            continue
        shape = shapes[0]
        if target.field == "text" and shape.tag != _P + "sp":
            unverified.add(f"Unsupported text target: {at}")
            continue
        if target.field == "cell":
            assert target.row is not None and target.col is not None
            if not shape.xpath(
                f"./a:graphic/a:graphicData/a:tbl/a:tr[{target.row + 1}]/a:tc[{target.col + 1}]"
            ):
                unverified.add(f"Missing cell: {at} row {target.row} col {target.col}")
                continue
            scope.cell(scope.slides[part], target.shape_id, target.row, target.col)
        else:
            scope.request(scope.slides[part], target.shape_id, target.field)
    result = scope.compare(original, candidate)
    result.unverified = sorted(unverified.union(result.unverified))
    return result

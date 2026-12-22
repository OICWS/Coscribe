"""Object identities within a PDF, independent of the writer's object numbers."""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
from typing import Any


@dataclass(frozen=True)
class Widget:
    name: str
    structure: bytes
    appearance: bytes


@dataclass(frozen=True)
class PageState:
    streams: tuple[bytes, ...]
    body: bytes | None
    actions: bytes
    tabs: bytes
    resources: bytes
    group: bytes
    geometry: bytes
    annotation_order: tuple[str, ...]
    annotations: tuple[bytes, ...]
    links: tuple[bytes, ...]
    widgets: tuple[Widget, ...]
    label: str | None

    @property
    def paint(self) -> tuple[tuple[bytes, ...], bytes, bytes]:
        return self.streams, self.resources, self.group


@dataclass(frozen=True)
class Snapshot:
    pages: tuple[PageState, ...]
    form_settings: bytes
    optional_content: bytes
    catalog_metadata: bytes
    fields: dict[str, bytes]
    values: dict[str, bytes]
    destinations: dict[str, bytes]
    outlines: tuple[bytes, ...]
    properties: dict[str, bytes]
    unverified: tuple[str, ...]


# These lossless filters give get_data() the decoded stream bytes. Image
# codecs such as DCT can return encoded bytes with color transforms pending.
_LOSSLESS = frozenset(
    {
        "/FlateDecode",
        "/Fl",
        "/LZWDecode",
        "/LZW",
        "/ASCII85Decode",
        "/A85",
        "/ASCIIHexDecode",
        "/AHx",
        "/RunLengthDecode",
        "/RL",
    }
)


def _stream_exclusions(stream: Any) -> tuple[str, ...]:
    filters = stream["/Filter"] if "/Filter" in stream else []
    for item in filters if isinstance(filters, list) else [filters]:
        if str(item.get_object()) not in _LOSSLESS:
            return ("/Length",)
    return ("/Length", "/Filter", "/DecodeParms")


class _Objects:
    def __init__(self, reader: Any):
        self.numbers = {page.indirect_reference: i for i, page in enumerate(reader.pages, 1)}
        # Each radio button has an export position in /Kids independently of
        # its position on the page. Track each one without following /Parent or /V.
        self.widgets: dict[int, bytes] = {}
        for n, page in enumerate(reader.pages, 1):
            counts: dict[str, int] = {}
            for ref in page["/Annots"] if "/Annots" in page else []:
                item = ref.get_object()
                if item.get("/Subtype") == "/Widget" and "/T" not in item:
                    name = _name(item)
                    counts[name] = counts.get(name, 0) + 1
                    self.widgets[id(item)] = sha256(f"{n}:{counts[name]}".encode()).digest()
        self.memo: dict[int, bytes] = {}
        self.active: set[int] = set()

    def digest(self, value: Any) -> bytes:
        # Destination references point into the page tree. Following them as dictionaries
        # would make every linked page change when just one footer changed.
        from pypdf.generic import IndirectObject, StreamObject

        if isinstance(value, IndirectObject):
            if value in self.numbers:
                return f"page {self.numbers[value]}".encode()
            value = value.get_object()
        if not isinstance(value, dict | list):
            return sha256((type(value).__name__ + repr(value)).encode()).digest()
        key = id(value)
        if key in self.memo:
            return self.memo[key]
        if key in self.active:
            return b"cycle"
        self.active.add(key)
        h = sha256()
        if isinstance(value, dict):
            h.update(b"dict")
            exclude: tuple[str, ...] = ()
            if isinstance(value, StreamObject):
                exclude = _stream_exclusions(value)
                h.update(sha256(value.get_data()).digest())
            for name, item in sorted(value.items()):
                if name in exclude:
                    continue
                h.update(self.digest(name))
                h.update(self.digest(item))
        else:
            h.update(b"array")
            for child in value:
                h.update(self.digest(child))
        self.active.remove(key)
        result = h.digest()
        self.memo[key] = result
        return result

    def attributes(self, obj: Any, exclude: tuple[str, ...]) -> bytes:
        return sha256(
            b"".join(
                self.digest(k) + self.digest(v) for k, v in sorted(obj.items()) if k not in exclude
            )
        ).digest()


def _name(field: Any) -> str:
    names = []
    seen: set[int] = set()
    while field is not None:
        if id(field) in seen:
            raise ValueError("Circular PDF form field")
        seen.add(id(field))
        if "/T" in field:
            names.append(str(field["/T"]))
        parent = field.get("/Parent")
        field = parent.get_object() if parent else None
    return ".".join(reversed(names))


def _body(page: Any) -> bytes | None:
    """Look for stable text away from running headers and footers."""
    if page.get("/Rotate", 0) or "/Contents" not in page:
        return None
    box = page["/CropBox"] if "/CropBox" in page else page["/MediaBox"]
    bottom, top = float(box[1]), float(box[3])
    margin = (top - bottom) / 10
    lines: list[str] = []

    def collect(text: str, cm: list[float], tm: list[float], font: Any, size: float) -> None:
        y = tm[4] * cm[1] + tm[5] * cm[3] + cm[5]
        if bottom + margin < y < top - margin and text.strip():
            lines.append(text.strip())

    try:
        page.extract_text(visitor_text=collect)
    except Exception:
        # This optional signal cannot invalidate the other structural checks.
        return None
    return sha256("\n".join(lines).encode()).digest() if lines else None


def _box_digest(value: Any, objects: _Objects) -> bytes:
    """A PDF rectangle accepts integer or real coordinates with the same numeric meaning."""
    from math import isfinite

    from pypdf.generic import FloatObject, NumberObject

    box = value.get_object() if value is not None else None
    if isinstance(box, list) and len(box) == 4:
        coords = [item.get_object() for item in box]
        if all(
            isinstance(n, NumberObject) or isinstance(n, FloatObject) and isfinite(n)
            for n in coords
        ):
            # No rounding: even a fractional shift less than one displayed pixel is collateral.
            return sha256(repr(tuple(n.as_integer_ratio() for n in coords)).encode()).digest()
    return objects.digest(value)


def _page(page: Any, objects: _Objects, label: str | None) -> PageState:
    streams = page["/Contents"] if "/Contents" in page else []
    links: list[bytes] = []
    annotation_order: list[str] = []
    annotations: list[bytes] = []
    widgets: list[Widget] = []
    for ref in page["/Annots"] if "/Annots" in page else []:
        item = ref.get_object()
        # Together with the ordered buckets, this reconstructs /Annots without
        # treating an allowed widget appearance update as a navigation change.
        annotation_order.append(str(item.get("/Subtype")))
        # Page membership is recorded by the containing array, field membership by name.
        if item.get("/Subtype") == "/Widget":
            structure = objects.attributes(item, ("/P", "/Parent", "/V", "/AP", "/AS"))
            appearance = objects.digest(item.get("/AP")) + objects.digest(item.get("/AS"))
            widgets.append(Widget(_name(item), structure, appearance))
        else:
            bucket = links if item.get("/Subtype") == "/Link" else annotations
            bucket.append(objects.attributes(item, ("/P", "/Parent")))
    boxes = ("/MediaBox", "/CropBox", "/ArtBox", "/BleedBox", "/TrimBox")
    geometry = b"".join(_box_digest(page.get(key), objects) for key in boxes)
    geometry += objects.digest(page.get("/Rotate")) + objects.digest(page.get("/UserUnit"))
    return PageState(
        tuple(objects.digest(s) for s in (streams if isinstance(streams, list) else [streams])),
        _body(page),
        objects.digest(page.get("/AA")),
        objects.digest(page.get("/Tabs")),
        objects.digest(page.get("/Resources")),
        objects.digest(page.get("/Group")),
        sha256(geometry).digest(),
        tuple(annotation_order),
        tuple(annotations),
        tuple(links),
        tuple(widgets),
        label,
    )


def _outlines(root: Any, objects: _Objects) -> tuple[bytes, ...]:
    result = []
    seen: set[int] = set()

    def walk(parent: Any, level: int) -> None:
        ref = parent.get("/First")
        while ref:
            item = ref.get_object()
            if id(item) in seen:
                raise ValueError("Circular PDF outline")
            seen.add(id(item))
            data = objects.attributes(item, ("/Parent", "/First", "/Last", "/Next", "/Prev"))
            result.append(level.to_bytes(4) + data)
            walk(item, level + 1)
            ref = item.get("/Next")

    if "/Outlines" in root:
        walk(root["/Outlines"], 0)
    return tuple(result)


def snapshot(data: bytes) -> Snapshot:
    """Inspect the page tree, form tree and navigation without rendering or rewriting."""
    from pypdf import PdfReader

    reader = PdfReader(BytesIO(data))
    root = reader.root_object
    objects = _Objects(reader)
    form: Any = root["/AcroForm"] if "/AcroForm" in root else {}
    gaps = ["XFA form"] if "/XFA" in form else []
    # Calculation order references the same mutable fields. Track names in order,
    # so a value edit cannot masquerade as a change to the form itself.
    settings = objects.attributes(form, ("/Fields", "/CO"))
    if "/CO" in form:
        settings += objects.digest([_name(ref.get_object()) for ref in form["/CO"]])
    fields: dict[str, bytes] = {}
    values: dict[str, bytes] = {}
    pending = list(form["/Fields"]) if "/Fields" in form else []
    seen: set[int] = set()
    while pending:
        item = pending.pop().get_object()
        if id(item) in seen:
            raise ValueError("Repeated PDF form field")
        seen.add(id(item))
        if "/T" in item:
            name = _name(item)
            if name in fields:
                gaps.append(f"duplicate field {name}")
            # A child owns its value. A merged widget owns its appearance separately.
            fields[name] = objects.attributes(item, ("/Parent", "/P", "/Kids", "/AP", "/AS"))
            # Retain membership and order even though the child's content is separate.
            if "/Kids" in item:
                identities = []
                for ref in item["/Kids"]:
                    child = ref.get_object()
                    if "/T" in child:
                        identities.append(objects.digest(child["/T"]))
                    elif id(child) in objects.widgets:
                        identities.append(objects.widgets[id(child)])
                    else:
                        gaps.append(f"unlocated child of field {name}")
                fields[name] += b"".join(identities)
            values[name] = objects.digest(item.get("/V"))
        if "/Kids" in item:
            pending.extend(item["/Kids"])
    labels = reader.page_labels if "/PageLabels" in root else [None] * len(reader.pages)
    pages = tuple(_page(p, objects, labels[i]) for i, p in enumerate(reader.pages))
    props = {str(k): objects.digest(v) for k, v in (reader.metadata or {}).items()}
    destinations = {
        str(name): objects.attributes(dest, ()) for name, dest in reader.named_destinations.items()
    }
    return Snapshot(
        pages,
        settings,
        objects.digest(root.get("/OCProperties")),
        objects.digest(root.get("/Metadata")),
        fields,
        values,
        destinations,
        _outlines(root, objects),
        props,
        tuple(gaps),
    )

"""What a PDF holds outside the words its pages draw, for `removal_check`."""

from __future__ import annotations

import re
import textwrap
from collections.abc import Iterator
from typing import Any

# The keys of a PDF whose texts are among those already read: bookmarks, form fields, notes,
# properties.
_PDF_READ = frozenset(
    "/Title /T /V /Contents /Author /Subject /Keywords /Creator /Producer".split()
)
_PDF_KEPT = {
    "PDF /DV": "default value of a form field",
    "PDF /Opt": "choice of a form field",
    "PDF /Alt": "picture description",
    "PDF /JS": "script",
    "PDF /AP": "text that a note or stamp draws",
    "PDF export value": "export value of a check box",
}
# Dates, fonts and numbers that a program writes for itself.
_PDF_OWN = frozenset(
    "/DA /M /CreationDate /ModDate /NM /ID /Lang /Registry /Ordering /CharSet /Panose".split()
)
# What a check box is called by the program that made it.
_PDF_CHECKED = frozenset({"/Off", "/Yes", "/On"})
# The streams with no words but a page's own, which were read, and attached files, whose size has
# no limit and whose names are listed as not read.
_PDF_DRAWING = frozenset(
    "/Contents /FontFile /FontFile2 /FontFile3 /ToUnicode /ColorSpace /DestOutputProfile /Thumb"
    " /Sound /F /UF".split()
)
_PDF_BINARY = frozenset({"/Image", "/EmbeddedFile"})
# The packets of an XFA form that say how a program shows it, not what it says.
_XFA_OWN = frozenset("config localeSet connectionSet sourceSet stylesheet xmpmeta".split())
_XFA_LINE = 150
# Stands between the elements a text is written over: a name can go on across it or end there.
JOINT = "\x1f"
NEW, LISTED, READ_TEXT, UNREAD = "new", "listed", "read", "unread"


def _stream(held: Any, reader: Any) -> str:
    """What a stream of a PDF says: a script, a form or the text a field is drawn with."""
    if held.get("/Subtype") == "/Form" and reader.pages:
        return str(reader.pages[0].extract_xform_text(held)) or _strings(held, reader)
    data = held.get_data()
    if data.lstrip()[:1] == b"<":
        return _xmp(held, JOINT)
    if data[:2] in (b"\xfe\xff", b"\xff\xfe"):
        return str(data, "utf-16", "replace")
    try:
        return str(data, "utf-8")
    except UnicodeDecodeError:
        return str(data, "latin-1")


def _strings(held: Any, reader: Any) -> str:
    """What a drawing writes when it leaves its fonts to the form it belongs to."""
    from pypdf.generic import ContentStream

    values = (value for held_by, _ in ContentStream(held, reader).operations for value in held_by)
    texts = (text for v in values for text in (v if isinstance(v, list) else [v]))
    return JOINT.join(text for text in texts if isinstance(text, str) and text[:1] != "/")


def _xmp(held: Any, joint: str = " ") -> str:
    """The texts of a PDF's XML properties, which can stand in an attribute too."""
    from lxml import etree

    parser = etree.XMLParser(resolve_entities=False, no_network=True, recover=True)
    data = held.get_object().get_data()
    root = etree.fromstring(data, parser) if data.strip() else None
    if root is None:
        return " ".join(data.decode("utf-8", "replace").split())
    values = [v for node in root.iter() for k, v in node.items() if k[-6:] != "xmptk"]
    said = " ".join([*values, joint.join(root.itertext())])
    return re.sub(rf"[^\S{JOINT}]+", " ", said).strip()


def _xfa_lines(reader: Any) -> Iterator[str]:
    """What an XFA form says, which the PDF's own fields need not repeat: its data first, then its
    labels. The form is one XML document, cut into pieces at any place."""
    from lxml import etree
    from pypdf.generic import StreamObject

    held = (reader.trailer["/Root"].get("/AcroForm") or {}).get("/XFA")
    held = held.get_object() if held is not None else []
    pieces = [piece.get_object() for piece in (held if isinstance(held, list) else [held])]
    data = b"".join(piece.get_data() for piece in pieces if isinstance(piece, StreamObject))
    parser = etree.XMLParser(resolve_entities=False, no_network=True, recover=True)
    root = etree.fromstring(data, parser) if data.strip() else None
    if root is None:
        return
    packets = [*root] if etree.QName(root).localname == "xdp" else [root]
    said: dict[str, dict[str, None]] = {"data": {}, "text": {}}
    for packet in packets:
        name = etree.QName(packet).localname if isinstance(packet.tag, str) else "config"
        if name not in _XFA_OWN:
            texts = (" ".join(text.split()) for text in packet.itertext())
            kind = "data" if name == "datasets" else "text"
            said[kind] |= dict.fromkeys(text for text in texts if text)
    for kind, found in said.items():
        for line in textwrap.wrap(" | ".join(found), _XFA_LINE):
            yield f"[{kind} of an XFA form] {line}"


def in_pdf(reader: Any) -> Iterator[str]:
    for key, value in (reader.metadata or {}).items():
        yield f"[property] {key.lstrip('/')}: {value}"
    held = reader.trailer["/Root"].get("/Metadata")
    if held is not None and (said := _xmp(held)):
        yield f"[property] XMP: {said}"
    for name in reader.attachments:
        yield f"[attached file, not read] {name}"
    kept: dict[str, dict[str, None]] = {}
    for key, said, told in pdf_pieces(reader):
        if told == UNREAD:
            yield f"[not looked into, could not be decoded] {key}"
        elif key == "PDF /XFA":
            continue
        elif (told == LISTED or key == "PDF /JS") and key != "PDF /Metadata" and said.strip():
            kept.setdefault(key, {})[" ".join(said.split())] = None
    for key, texts in kept.items():
        yield f"[{_PDF_KEPT.get(key, 'text under ' + key)}] {' | '.join(texts)}"
    try:
        yield from _xfa_lines(reader)
    except Exception:
        yield "[not looked into, could not be decoded] XFA form"
    for number, page in enumerate(reader.pages, 1):
        for note in page.get("/Annots") or []:
            held = note.get_object()
            # A form field keeps its name where a note keeps its author.
            who = held.get("/T") if held.get("/Subtype") != "/Widget" else None
            if (said := held.get("/Contents")) or who:
                yield f"[note on page {number}{f' by {who}' if who else ''}] {said or ''}".rstrip()


def _named(key: str, held: Any) -> Iterator[tuple[str, Any]]:
    """The entries of a PDF's dictionary. All that a note draws goes by the key of its look, while
    the look of a form field repeats a value that was read. A check box has one look for each of
    its values, under the name of the value."""
    from pypdf.generic import StreamObject, TextStringObject

    if held.get("/Subtype") == "/Widget" and "/AP" in held:
        look = held["/AP"]
        looks = look["/N"] if "/N" in look else {}
        if not isinstance(looks, StreamObject):
            names = (name for name in looks if name not in _PDF_CHECKED)
            yield from (("export value", TextStringObject(name[1:])) for name in names)
    for name, entry in held.items():
        if key == "/AP" and name not in _PDF_DRAWING and name not in _PDF_OWN:
            name = key
        elif name == "/AP" and held.get("/Subtype") == "/Widget":
            name = "/N"
        yield name, entry


def read_elsewhere(reader: Any) -> Iterator[tuple[str, str]]:
    """The texts that the reader of the request check gives too, but not all of them: it leaves out
    the name of an empty form field, and what a field draws can differ from its value."""
    for key, said, told in pdf_pieces(reader):
        if told == READ_TEXT and key.removeprefix("PDF ") in {*_PDF_READ, "/N"}:
            yield key, said


def pdf_pieces(reader: Any) -> Iterator[tuple[str, str, str]]:
    """Every text a PDF holds outside what its pages draw, with the key it stands under."""
    from pypdf.generic import IndirectObject, StreamObject, TextStringObject

    root = reader.trailer["/Root"].get_object()
    stack: list[tuple[str, Any]] = [*root.items(), ("/Info", reader.trailer.get("/Info"))]
    seen: set[int] = set()
    while stack:
        key, held = stack.pop()
        if isinstance(held, IndirectObject):
            if held.idnum in seen:
                continue
            seen.add(held.idnum)
            held = held.get_object()
        if isinstance(held, TextStringObject):
            # A program counts its check boxes, and an ID or a phone number is longer.
            counted = key == "export value" and re.fullmatch(r"\d{1,6}", held)
            told = NEW if key in _PDF_OWN or counted else LISTED
            yield f"PDF {key}", str(held), READ_TEXT if key in _PDF_READ else told
        elif isinstance(held, dict):
            stack += _named(key, held)
            # The pages' own contents were read, and a picture or a font has no words.
            kinds = {held.get("/Subtype"), held.get("/Type")}
            drawn = key in _PDF_DRAWING or not kinds.isdisjoint(_PDF_BINARY)
            if isinstance(held, StreamObject) and not drawn:
                own = key == "/AP" or held is root.get("/Metadata")
                try:
                    yield f"PDF {key}", _stream(held, reader), LISTED if own else READ_TEXT
                except Exception:
                    yield f"PDF {key}", "", UNREAD
        elif isinstance(held, list):
            stack += [(key, item) for item in held]

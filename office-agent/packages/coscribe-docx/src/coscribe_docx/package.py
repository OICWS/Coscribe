"""A Word file as its zip parts, found by the links between them rather than by name.

For what python-docx does not know: comment threads, single tracked changes, and the text of
headers, footers and notes. A Strict Open XML file is read as if it were an ordinary one, but
never written: nothing here can turn it back."""

from __future__ import annotations

import io
import posixpath
import zipfile
from collections.abc import Iterator
from typing import Any

from lxml import etree

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
W14_NS = "http://schemas.microsoft.com/office/word/2010/wordml"
W15_NS = "http://schemas.microsoft.com/office/word/2012/wordml"
MC_NS = "http://schemas.openxmlformats.org/markup-compatibility/2006"
_REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
_CT_NS = "http://schemas.openxmlformats.org/package/2006/content-types"
LINKS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
W = f"{{{W_NS}}}"
W14 = f"{{{W14_NS}}}"
W15 = f"{{{W15_NS}}}"

COMMENTS = (
    "comments.xml",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.comments+xml",
    f"{LINKS}/comments",
)
COMMENTS_EX = (
    "commentsExtended.xml",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.commentsExtended+xml",
    "http://schemas.microsoft.com/office/2011/relationships/commentsExtended",
)
# The parts besides the body that hold text a reader sees.
_STORIES = {f"{LINKS}/{kind}" for kind in ("header", "footer", "footnotes", "endnotes")}
_STRICT = (
    ("http://purl.oclc.org/ooxml/wordprocessingml/main", W_NS),
    ("http://purl.oclc.org/ooxml/officeDocument/relationships", LINKS),
)


def _parse(data: bytes) -> Any:
    parser = etree.XMLParser(resolve_entities=False, load_dtd=False, no_network=True)
    root = etree.fromstring(data, parser=parser)
    if root.getroottree().docinfo.doctype:
        raise ValueError("Unexpected DOCTYPE in a Word package")
    return root


def serialized(root: Any) -> bytes:
    return bytes(etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True))


def _is_strict(root: Any) -> bool:
    return any(uri == strict for uri in root.nsmap.values() for strict, _ in _STRICT)


def part_path(source: str, target: str) -> str:
    return posixpath.normpath(posixpath.join("/", posixpath.dirname(source), target)).lstrip("/")


def checked_link(root: Any, kind: str) -> str:
    """One internal main document, and at most one internal settings part."""
    links = [
        link for link in (root if root is not None else ()) if link.get("Type") == f"{LINKS}/{kind}"
    ]
    if kind == "settings" and root is None:
        return ""
    if (
        root is None
        or root.tag != f"{{{_REL_NS}}}Relationships"
        or len(links) > 1
        or (kind == "officeDocument" and not links)
        or any(
            link.tag != f"{{{_REL_NS}}}Relationship"
            or not link.get("Target")
            or link.get("TargetMode", "Internal") != "Internal"
            for link in links
        )
    ):
        what = "document" if kind == "officeDocument" else "settings"
        raise ValueError(f"Missing or ambiguous Word {what} relationship.")
    return str(links[0].get("Target")) if links else ""


class Package:
    """The .docx zip as named parts, with the XML ones parsed on demand. Without `body`, only the
    headers, footers and notes are read: a long body takes many times its size in memory."""

    def __init__(self, data: bytes, *, body: bool = True) -> None:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            self._entries = {name: z.read(name) for name in z.namelist()}
        self._parsed: dict[str, Any] = {}
        self._read: dict[str, bytes] = {}
        self.strict = False
        links = self._linked("", f"{LINKS}/officeDocument")
        self.main = next(links, "word/document.xml")
        self._body = body
        self.document: Any = self.xml(self.main) if body else None
        if self.document is None and (body or self.main not in self._entries):
            raise ValueError(f"not a Word document: {self.main} is missing")
        self._folder, name = posixpath.split(self.main)
        self.rels = posixpath.join(self._folder, "_rels", f"{name}.rels")

    def xml(self, name: str) -> Any:
        if name not in self._parsed:
            raw = self._entries.get(name)
            root = None if raw is None else _parse(raw)
            if root is not None:
                text = etree.tostring(root)
                # The links of a Strict file name it only in the kind of each link.
                if _is_strict(root) or (name.endswith(".rels") and _STRICT[1][0].encode() in text):
                    self.strict = True
                    for strict, ordinary in _STRICT:
                        text = text.replace(strict.encode(), ordinary.encode())
                    root = _parse(text)
                self._read[name] = text
            self._parsed[name] = root
        return self._parsed[name]

    def _linked(self, source: str, *kinds: str) -> Iterator[str]:
        """The parts of these kinds that a part links to, in the order of its links."""
        folder, name = posixpath.split(source)
        rels = self.xml(posixpath.join(folder, "_rels", f"{name}.rels"))
        for rel in rels if rels is not None else ():
            if rel.get("Type") in kinds and rel.get("TargetMode") != "External":
                yield part_path(source, rel.get("Target", ""))

    def types(self, kind: str) -> Iterator[tuple[str, str]]:
        """Each part the document links to as this kind, with the content type it is given."""
        root = self.xml("[Content_Types].xml")
        types = {
            (node.get("PartName") or f".{node.get('Extension')}").lower(): node.get("ContentType")
            for node in (root if root is not None else ())
        }
        for name in dict.fromkeys(self._linked(self.main, f"{LINKS}/{kind}")):
            named = types.get(f"/{name}".lower())
            yield name, named or types.get(posixpath.splitext(name)[1].lower()) or ""

    def stories(self) -> list[tuple[str, Any]]:
        """The body, then each header, footer and note part, once."""
        first = [self.main] if self._body else []
        names = dict.fromkeys([*first, *self._linked(self.main, *_STORIES)])
        return [(name, root) for name in names if (root := self.xml(name)) is not None]

    def shown(self) -> Iterator[tuple[str, Any]]:
        """Each story a reader of the pages sees, with its name: first the body, which has none,
        then its sections' headers and footers and the notes it refers to, numbered in order."""
        body = self.document.find(f"{W}body")
        if body is None:
            raise ValueError("not a Word document: it has no body")
        yield "", body
        links = self.xml(self.rels)
        targets = {
            rel.get("Id"): rel.get("Target", "") for rel in (links if links is not None else ())
        }
        for kind in ("header", "footer"):
            named = (targets.get(ref.get(f"{{{LINKS}}}id")) for ref in self._references(kind))
            for number, target in enumerate(dict.fromkeys(filter(None, named)), 1):
                path = posixpath.normpath(posixpath.join("/", self._folder, target)).lstrip("/")
                if (root := self.xml(path)) is not None:
                    yield f"{kind} {number}", root
        for kind in ("footnote", "endnote"):
            part = self.existing(("", "", f"{LINKS}/{kind}s"))
            notes = {note.get(f"{W}id"): note for note in (part if part is not None else ())}
            ids = dict.fromkeys(ref.get(f"{W}id") for ref in self._references(kind))
            for number, note in enumerate(ids, 1):
                if note in notes:
                    yield f"{kind} {number}", notes[note]
            # The line above the notes, which a person can replace with words.
            for note in notes.values() if ids else ():
                words = any((t.text or "").strip() for t in note.iter(f"{W}t"))
                if words and note.get(f"{W}type", "normal") != "normal":
                    yield f"{kind} separator", note

    def _references(self, kind: str) -> Iterator[Any]:
        for reference in self.document.iter(f"{W}{kind}Reference"):
            if next(reference.iterancestors(f"{W}del", f"{W}moveFrom"), None) is None:
                yield reference

    def existing(self, spec: tuple[str, str, str]) -> Any:
        """The document's part of this kind, or None."""
        found = (self.xml(name) for name in self._linked(self.main, spec[2]))
        return next((root for root in found if root is not None), None)

    def part(self, spec: tuple[str, str, str], root_tag: str, nsmap: dict[str, str]) -> Any:
        """The document's part of this kind, created when missing."""
        found = self.existing(spec)
        if found is not None:
            return found
        name, content_type, rel_type = spec
        stem = name.removesuffix(".xml")
        names = (posixpath.join(self._folder, f"{stem}{n or ''}.xml") for n in range(1000))
        path = next(n for n in names if n not in self._entries and self._parsed.get(n) is None)
        root = etree.Element(root_tag, nsmap=nsmap)
        self._parsed[path] = root
        rels = self.xml(self.rels)
        if rels is None:
            rels = self._parsed[self.rels] = etree.Element(
                f"{{{_REL_NS}}}Relationships", nsmap={None: _REL_NS}
            )
        used = {rel.get("Id") for rel in rels}
        rel_id = next(f"rId{n}" for n in range(1, len(used) + 2) if f"rId{n}" not in used)
        etree.SubElement(
            rels,
            f"{{{_REL_NS}}}Relationship",
            Id=rel_id,
            Type=rel_type,
            Target=posixpath.basename(path),
        )
        etree.SubElement(
            self.xml("[Content_Types].xml"),
            f"{{{_CT_NS}}}Override",
            PartName=f"/{path}",
            ContentType=content_type,
        )
        return root

    def replace(self, old: Any, new: Any) -> Any:
        """Put another root in a part's place: lxml declares no namespace on an existing one."""
        for name, tree in self._parsed.items():
            if tree is old:
                self._parsed[name] = new
        return new

    def changed(self) -> dict[str, bytes]:
        """The parts that are new or no longer say what was read, as they will be saved."""
        return {
            name: serialized(root)
            for name, root in self._parsed.items()
            if root is not None and etree.tostring(root) != self._read.get(name)
        }

    def to_bytes(self) -> bytes:
        if self.strict:
            raise ValueError(
                "this file is saved as Strict Open XML, which can be read here but not edited: "
                "save it as an ordinary Word document (.docx) first"
            )
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            for name, data in (self._entries | self.changed()).items():
                z.writestr(name, data)
        return out.getvalue()

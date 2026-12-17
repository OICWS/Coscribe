"""Check Word paragraph edits against the package that would be published (0084)."""

from __future__ import annotations

import hashlib
import posixpath
from collections.abc import Iterator
from io import BytesIO
from pathlib import Path
from typing import Any
from uuid import uuid4
from zipfile import ZipFile

from ....runtime import current_agent
from ..._document_commit import CommitFiles, SingleFileCommit
from ..._native_docx_tracks._constants import W14, W
from ._xml import _locate_paragraph, _TrackedDocxHost

_R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
Fields = dict[str, Any]


def _parse(data: bytes) -> Any:
    from lxml import etree

    return etree.fromstring(
        data, parser=etree.XMLParser(resolve_entities=False, remove_blank_text=True)
    )


def _xml(node: Any) -> tuple[Any, ...]:
    # Namespace prefixes and attribute order are serialization choices.
    children = tuple(_xml(child) for child in node if isinstance(child.tag, str))
    return node.tag, dict(node.attrib), node.text, children


def _body(data: bytes) -> Fields:
    root = _parse(data)
    fields: Fields = {}
    # A section break can live inside the very paragraph the user selected.
    for i, section in enumerate(root.iter(W + "sectPr"), 1):
        for kind in ("header", "footer"):
            for ref in section.findall(W + kind + "Reference"):
                role = ref.get(W + "type")
                fields[f"{kind} section {i} {role}"] = ref.get(_R + "id")
                section.remove(ref)
        fields[f"section {i}"] = _xml(section)
        section.clear()
    # Inner paragraphs (for example text boxes) have their own scope.
    paragraphs = list(root.iter(W + "p"))
    for i, paragraph in reversed(list(enumerate(paragraphs, 1))):
        fields[f"paragraph ID {i}"] = paragraph.attrib.pop(W14 + "paraId", None)
        props = paragraph.find(W + "pPr")
        if props is not None:
            fields[f"paragraph properties {i}"] = _xml(props)
            paragraph.remove(props)
        fields[f"paragraph {i}"] = _xml(paragraph)
        paragraph.clear()
    fields["body structure"] = _xml(root.find(W + "body"))
    return fields


def _relationships(
    package: ZipFile, source: str
) -> Iterator[tuple[str, dict[str, str], str | None]]:
    base, name = posixpath.split(source)
    rels = posixpath.join(base, "_rels", name + ".rels")
    for rel in _parse(package.read(rels)) if rels in package.namelist() else ():
        path = None
        if rel.get("TargetMode") != "External":
            path = posixpath.normpath(posixpath.join(base, rel.get("Target"))).lstrip("/")
        yield rel.get("Id"), dict(rel.attrib), path


def _story(package: ZipFile, story: str) -> tuple[Any, ...]:
    # A hyperlink can be redirected or a logo replaced without touching the
    # story XML. External targets are compared as links, never fetched.
    dependencies = {
        rid: (attrs, hashlib.sha256(package.read(path)).digest() if path is not None else None)
        for rid, attrs, path in _relationships(package, story)
    }
    return _xml(_parse(package.read(story))), dependencies


def _related(package: ZipFile, main: str, fields: Fields) -> dict[str, bytes]:
    parts: dict[str, bytes] = {}
    stories: dict[str, str] = {}
    for rid, attrs, path in _relationships(package, main):
        fields[f"relationship {rid}"] = attrs
        if path is None:
            continue
        kind = attrs["Type"].rsplit("/", 1)[-1]
        if kind in ("styles", "numbering"):
            parts[kind] = package.read(path)
        elif kind in ("header", "footer"):
            stories[rid] = path
    # An absent reference means inheritance. Never materialize the effective
    # header when checking it, even when both stories show identical words.
    for key, value in fields.items():
        if key.startswith(("header section ", "footer section ")):
            try:
                fields[key] = (value, _story(package, stories[value]))
            except KeyError as exc:
                raise ValueError(f"Word save refused, collateral change to {key}") from exc
    return parts


def _definitions(data: bytes) -> Fields:
    root = _parse(data)
    fields: Fields = {}
    tags = {
        W + "style": ("style", "styleId"),
        W + "abstractNum": ("numbering", "abstractNumId"),
        W + "num": ("list", "numId"),
    }
    for child in list(root):
        if child.tag in tags:
            kind, attr = tags[child.tag]
            fields[f"{kind} {child.get(W + attr)}"] = _xml(child)
            root.remove(child)
    fields["defaults"] = _xml(root)
    return fields


def _changed(before: Fields, after: Fields) -> set[str]:
    absent = object()
    return {
        k for k in before.keys() | after.keys() if before.get(k, absent) != after.get(k, absent)
    }


def _snapshot(data: bytes, main: str) -> tuple[Fields, dict[str, bytes]]:
    with ZipFile(BytesIO(data)) as package:
        fields = _body(package.read(main))
        return fields, _related(package, main, fields)


def compare(
    original: bytes, candidate: bytes, main: str = "word/document.xml"
) -> tuple[Fields, Fields]:
    before, shared = _snapshot(original, main)
    after, saved = _snapshot(candidate, main)
    # Styles can dwarf the document body. Parse individual definitions only
    # if the shared part changed, including a part being added or dropped.
    for kind in shared.keys() | saved.keys():
        if shared.get(kind) == saved.get(kind):
            continue
        for fields, parts in ((before, shared), (after, saved)):
            if kind in parts:
                definitions = _definitions(parts[kind])
                fields[kind + " defaults"] = definitions.pop("defaults")
                fields.update(definitions)
    return before, after


class ParagraphEdit(SingleFileCommit):
    """One interactive call, with the same reservation as other document editors."""

    def __init__(self, path: Path, action: str) -> None:
        from docx import Document

        self.files = CommitFiles({}, path)
        evidence = {"operation_id": uuid4().hex, "actor": current_agent.get(), "action": action}
        super().__init__({}, evidence, lambda _: None)
        self.capture()
        self.original = path.read_bytes()
        if hashlib.sha256(self.original).hexdigest() != self.evidence["base"]["target"]:
            raise ValueError(self.changed)
        self.document = Document(BytesIO(self.original))
        self.targets: set[Any] = set()
        self.checked: bytes

    def locate(
        self, find: str, before: str, after: str, ignore_case: bool
    ) -> tuple[_TrackedDocxHost, str]:
        host = _TrackedDocxHost(self.document)
        root = self.document.element
        para_id = _locate_paragraph(root, find, before, after, ignore_case=ignore_case)
        self.targets.add(host._find_para(root, para_id))
        return host, para_id

    def resolve(self) -> CommitFiles:
        return self.files

    def prepare(self, inputs: dict[str, BytesIO], stage: Path) -> dict[str, Any]:
        from coscribe_pptx._ooxml_validate import assert_wml_valid

        assert_wml_valid(self.document.element, "tracked_docx_edit")
        selected = {
            f"paragraph {i}"
            for i, p in enumerate(self.document.element.iter(W + "p"), 1)
            if p in self.targets
        }
        expected = _body(self.document.part.blob)
        self.document.save(str(stage))
        data = stage.read_bytes()
        self.checked = hashlib.sha256(data).digest()
        before, after = compare(self.original, data, str(self.document.part.partname).lstrip("/"))
        changed = _changed(before, after)
        generated = {
            key
            for key in changed
            if key.startswith("paragraph ID ") and before.get(key) is None and expected.get(key)
        }
        collateral = changed - selected - generated
        # A serializer may also change the requested paragraph or drop the edit.
        collateral.update(k for k in selected | generated if expected.get(k) != after.get(k))
        if collateral:
            raise ValueError(
                "Word save refused, collateral changes to " + ", ".join(sorted(collateral)[:12])
            )
        return {
            "receipt": {
                "requested": sorted(changed & selected),
                "allowed_consequences": sorted(generated),
                "collateral": [],
            }
        }

    def valid(self, data: BytesIO, report: dict[str, Any]) -> bool:
        return hashlib.sha256(data.getbuffer()).digest() == self.checked

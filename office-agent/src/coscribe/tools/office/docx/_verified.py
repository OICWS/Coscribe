"""Compare the Word edit plan with the package that would be published (0084)."""

from __future__ import annotations

import hashlib
from copy import deepcopy
from functools import cached_property, partial
from io import BytesIO
from pathlib import Path
from typing import Any, NamedTuple
from uuid import uuid4
from zipfile import ZipFile

from coscribe_docx import Fields, body_fields, compare_fields, differences, unlinked, untyped
from coscribe_docx.package import COMMENTS, Package
from coscribe_ooxml import assert_wml_valid
from lxml import etree

from ....runtime import current_agent
from ..._document_commit import CommitFiles, SingleFileCommit
from ..._native_docx_tracks._constants import W14, W
from ..._native_docx_tracks.spans import Plan
from ._locate import _locate_paragraph, _locate_replacement
from ._named_styles import ADDED, list_definitions
from ._tracked import Revision, own_text, revisions
from ._xml import _TrackedDocxHost

_ASSETS = ("word/media/", "word/embeddings/", "word/charts/")
_RELATIONS = {
    "EditDocumentStructure": {"hyperlink", "numbering"},
    "AddDocumentChart": {"chart"},
    "AddDocumentImage": {"image"},
    "EmbedDocumentFile": {"image", "oleObject"},
    "EditDocumentReview": {"comments", "commentsExtended"},
    "AcceptTrackedChanges": set(),
    "RejectTrackedChanges": set(),
}
_BODY = ("paragraph ", "body structure")


class _Revision(NamedTuple):
    attributes: dict[str, str]
    text: str
    anchors: frozenset[tuple[str, str]]
    markup: bytes


class _Keys:
    """The name of each revision in the comparison. Where the original file gives one ID to
    changes of several authors, the author is part of the name."""

    def __init__(self, found: list[Revision]) -> None:
        authors: dict[tuple[str, str], set[str]] = {}
        for revision in found:
            authors.setdefault((revision.element.tag, revision.id), set()).add(revision.author)
        self.shared = {key for key, names in authors.items() if len(names) > 1}

    def __call__(self, revision: Revision) -> str:
        tag = revision.element.tag
        by = f" by {revision.author}" if (tag, revision.id) in self.shared else ""
        return f"revision {tag[len(W) :]} {revision.id}{by}"

    def fields(self, found: list[Revision]) -> Fields:
        changes: Fields = {}
        for revision in found:
            node = revision.element
            changes.setdefault(self(revision), []).append(
                _Revision(
                    dict(node.attrib),
                    own_text(node),
                    frozenset(
                        (mark.tag, mark.get(W + "id", ""))
                        for mark in node.iter(
                            W + "commentRangeStart", W + "commentRangeEnd", W + "commentReference"
                        )
                    ),
                    etree.tostring(node, method="c14n", exclusive=True, with_tail=False),
                )
            )
        return changes


def _design_scope(
    place: str, near: str, document: Any, before: Fields, after: Fields
) -> tuple[set[str], set[str]]:
    # Word builds the design in a private copy. The caller can select its placement,
    # never the rest of the stories or arbitrary edits to shared definitions.
    if place.startswith(("header", "footer")):
        key = place.split("-")[0] + " section 1 default"
        link = f"relationship {after[key][0]}" if key in after else ""
        return {key}, {link} if link and link not in before else set()
    at = 1
    replaced = 1 if place == "paragraph" else 0
    if place == "start":
        # Word removes a previous cover gallery control before inserting the new one.
        for control in document.element.xpath(
            ".//w:sdt[w:sdtPr//w:docPartGallery[@w:val='Cover Pages']]"
        ):
            at += len(control.xpath("preceding::w:p", namespaces={"w": W[1:-1]}))
            replaced = len(list(control.iter(W + "p")))
            break
    if place == "paragraph" and near:
        for index, paragraph in enumerate(document.element.iter(W + "p"), 1):
            if near in "".join(node.text or "" for node in paragraph.iter(W + "t")):
                at = index
                break
        else:
            raise ValueError("No paragraph contains the near_text given.")
    # Insertions shift every subsequent index. Those paragraphs still have
    # to compare equal at their new positions, including IDs and formatting.
    old = sum(k.startswith("paragraph ID ") for k in before)
    new = sum(k.startswith("paragraph ID ") for k in after)
    shift = new - old
    targets = {"body structure"}
    for prefix in ("paragraph ", "paragraph properties ", "paragraph ID "):
        for i in range(1, old + 1):
            if at <= i < at + replaced:
                continue
            if before.get(f"{prefix}{i}") != after.get(f"{prefix}{i if i < at else i + shift}"):
                raise ValueError(f"Word save refused, collateral changes to {prefix}{i}")
        targets.update(f"{prefix}{i}" for i in range(at, max(old, new) + 1))
    return targets, set()


class WordEdit(SingleFileCommit):
    """One interactive call, with the same reservation as other document editors."""

    def __init__(
        self, path: Path, action: str, output: Path | None = None, *, asset: Path | None = None
    ) -> None:
        target = output or path
        sources = {"source": path} if target != path else {}
        self.files = CommitFiles(sources, target, (asset,) if asset else ())
        evidence = {"operation_id": uuid4().hex, "actor": current_agent.get(), "action": action}
        super().__init__({}, evidence, lambda _: None)
        self.capture()
        base = self.evidence["base"]
        if sources and base["target"] is not None:
            raise ValueError(self.changed)
        self.original = path.read_bytes()
        if hashlib.sha256(self.original).hexdigest() != base.get("source", base["target"]):
            raise ValueError(self.changed)
        self.action = action
        self.candidate: bytes | None = None
        self.design: tuple[str, str] | None = None
        self.revisions: Fields = {}
        self.selected: set[str] = set()
        self.around: set[str] = set()
        self.planned: Fields = {}
        self.parts: dict[str, bytes] = {}
        self.definitions: set[str] = set()
        self.checked: bytes

    @cached_property
    def document(self) -> Any:
        from docx import Document

        return Document(BytesIO(self.original))

    def resolve(self) -> CommitFiles:
        return self.files

    def _before(self, part: str) -> Any:
        return Package(self.original).xml(part)

    def select_revisions(
        self, *, author: str = "", operations: list[dict[str, Any]] | None = None
    ) -> None:
        """Bind the call to the changes it names, read from the file before any is settled."""
        found = revisions(Package(self.original))
        self.keys = _Keys(found)
        self.revisions = self.keys.fields(found)
        if operations is None:
            chosen = [r for r in found if author in ("", r.author)]
        else:
            every = any(op.get("op") in ("accept_all", "reject_all") for op in operations)
            ids = {
                str(op.get("change")) for op in operations if op.get("op") in ("accept", "reject")
            }
            chosen = [r for r in found if every or r.id in ids]
        self.selected = {self.keys(revision) for revision in chosen}
        inner = {revision.element for revision in chosen}
        self.around = {
            self.keys(revision)
            for revision in found
            if any(e is not revision.element and e in inner for e in revision.element.iter())
        } - self.selected

    def plan_review(self, package: Package, left: list[tuple[Revision, str]]) -> None:
        """Take the edited parts as the plan, except for changes nobody asked to settle."""
        self.candidate = package.to_bytes()
        self.parts = {
            name: data
            for name, data in package.changed().items()
            if name not in (package.main, package.rels, "[Content_Types].xml")
        }
        for name, root in package.stories():
            if name == package.main or name in self.parts:
                assert_wml_valid(root, self.action, before=partial(self._before, name))
        if (comments := package.existing(COMMENTS)) is not None:
            assert_wml_valid(
                comments,
                f"{self.action} comments",
                before=lambda: Package(self.original).existing(COMMENTS),
            )
        self.planned = body_fields(etree.tostring(package.document))
        kept = {self.keys(revision) for revision, _ in left}
        for key, edited in self.keys.fields(revisions(package)).items():
            original = self.revisions.get(key)
            if original is None:
                continue
            # A comment can split a run inside a pending insertion. Only the exact planned
            # markup is eligible, with its original text and revision intact. An insertion
            # another one parted has two halves with one id.
            commented = (
                key.startswith("revision ins ")
                and len(original) == len(edited)
                and all(
                    old.attributes == new.attributes
                    and old.text == new.text
                    and old.anchors <= new.anchors
                    for old, new in zip(original, edited, strict=True)
                )
            )
            if key in kept or key in self.around or (key not in self.selected and commented):
                self.planned[key] = edited
        self._plan_links(package.xml(package.rels))

    def _plan_links(self, links: Any) -> None:
        # A new image of the expected type can still point to a different file.
        for rel in links:
            if rel.get("Type").split("/")[-1] in _RELATIONS[self.action]:
                self.planned[f"relationship {rel.get('Id')}"] = dict(rel.attrib)

    def _plan_document(self) -> None:
        doc = self.document
        name = str(doc.part.partname).lstrip("/")
        assert_wml_valid(doc.element, self.action, before=partial(self._before, name))
        self.planned = body_fields(doc.part.blob)
        if self.action in _RELATIONS:
            self._plan_links(etree.fromstring(doc.part.rels.xml))
        if self.action in ("AddDocumentChart", "AddDocumentImage", "EmbedDocumentFile"):
            self.parts = {
                str(part.partname)[1:]: part.blob
                for part in doc.part.package.iter_parts()
                if str(part.partname)[1:].startswith(_ASSETS)
            }
            # A new chart links to the workbook that holds its numbers.
            self.parts.update(
                (part.partname.rels_uri[1:], part.rels.xml)
                for part in doc.part.package.iter_parts()
                if str(part.partname)[1:].startswith(_ASSETS) and len(getattr(part, "rels", ()))
            )
        if self.action == "EditDocumentStructure":
            # Built-in styles the file left out are added with their list, and restarting an
            # ordered list adds a list instance. Neither may redefine an existing one.
            self.definitions = {
                f"style {style.style_id}"
                for style in doc.styles
                if ADDED.fullmatch(style.name or "")
            }
            self.definitions.add("numbering defaults")
            self.definitions |= list_definitions(doc)

    def prepare(self, inputs: dict[str, BytesIO], stage: Path) -> dict[str, Any]:
        if self.candidate is None:
            self._plan_document()
            self.document.save(str(stage))
        else:
            stage.write_bytes(self.candidate)
        data = stage.read_bytes()
        self.checked = hashlib.sha256(data).digest()
        main = str(self.document.part.partname).lstrip("/")
        before, after = compare_fields(self.original, data, main)
        if self.revisions:
            before.update(self.revisions)
            after.update(self.keys.fields(revisions(Package(data))))
        if self.parts:
            with ZipFile(BytesIO(self.original)) as original, ZipFile(BytesIO(data)) as saved:
                for part, value in self.parts.items():
                    if part in original.namelist():
                        before[part] = original.read(part)
                    if part in saved.namelist():
                        after[part] = saved.read(part)
                    self.planned[part] = value
        requested, generated = self.scope(before, after)
        report = differences(before, after, requested, generated)
        # python-docx writes only parts something links to, as Word does.
        leftover = [key for key in report.collateral if unlinked(key)]
        collateral = set(report.collateral) - set(leftover)
        # Check intended values too. A serializer can alter a selected field or omit it.
        if not self.design:
            missing = object()
            collateral.update(
                k
                for k in requested | generated
                if k not in self.definitions
                and self.planned.get(k, missing) != after.get(k, missing)
            )
        if collateral:
            raise ValueError(
                "Word save refused, collateral changes to " + ", ".join(sorted(collateral)[:12])
            )
        receipt = {
            "requested": report.requested,
            "allowed_consequences": report.allowed,
            "collateral": [],
        }
        if leftover:
            receipt["not_kept"] = leftover
        return {"receipt": receipt}

    def scope(self, before: Fields, after: Fields) -> tuple[set[str], set[str]]:
        if self.design:
            requested, generated = _design_scope(*self.design, self.document, before, after)
            # Word itself wrote this file, with its own settings and shared parts.
            return requested, generated | {k for k in before.keys() | after.keys() if untyped(k)}
        # Bind against the in-memory plan, including the old positions of removed blocks.
        body = {k for k in before.keys() | self.planned.keys() if k.startswith(_BODY)}
        changed = set(differences(before, self.planned, body, set()).requested)
        allowed = {k for k in self.planned.keys() - before.keys() if k.startswith("relationship ")}
        allowed.update(self.definitions & (after.keys() - before.keys()))
        if self.action in ("AcceptTrackedChanges", "RejectTrackedChanges", "EditDocumentReview"):
            allowed.update(self.revisions.keys() & self.planned.keys() | self.around)
            # A header is compared with the section that shows it. Its own part is in the plan.
            for key in before.keys() & after.keys():
                if key.startswith(("header section ", "footer section ")):
                    (link, (_, linked)), (new_link, (_, new_linked)) = before[key], after[key]
                    if link == new_link and linked == new_linked and self._is_planned(link):
                        self.planned[key] = after[key]
                        allowed.add(key)
            parts = {k for k in self.parts if before.get(k) != self.parts[k]}
            return self.selected | parts, allowed | changed
        allowed.update(k for k in self.parts if k not in before)
        return changed, allowed

    def _is_planned(self, link: str) -> bool:
        part = self.document.part.rels[link].target_part.partname
        return str(part).lstrip("/") in self.parts

    def valid(self, data: BytesIO, report: dict[str, Any]) -> bool:
        return hashlib.sha256(data.getbuffer()).digest() == self.checked


class ParagraphEdit(WordEdit):
    def __init__(self, path: Path, action: str) -> None:
        super().__init__(path, action)
        self.plans: dict[Any, Plan] = {}

    def locate(
        self, find: str, before: str, after: str, ignore_case: bool
    ) -> tuple[_TrackedDocxHost, str]:
        host = _TrackedDocxHost(self.document)
        root = self.document.element
        locate = _locate_replacement if self.action == "ReplaceDocumentText" else _locate_paragraph
        para_id = locate(root, find, before, after, ignore_case=ignore_case)
        host.plans = self.plans
        return host, para_id

    def prepare(self, inputs: dict[str, BytesIO], stage: Path) -> dict[str, Any]:
        result = super().prepare(inputs, stage)
        # The comparison of the file lets a named paragraph change in any way.
        main = str(self.document.part.partname).lstrip("/")
        parser = etree.XMLParser(resolve_entities=False)
        original, saved = (
            list(etree.fromstring(ZipFile(source).read(main), parser=parser).iter(W + "p"))
            for source in (BytesIO(self.original), stage)
        )
        for old, new in zip(original, saved, strict=True):
            if old.get(W14 + "paraId") is None:
                # Every paragraph gets an id before an edit, also those of a text box in this one.
                new.attrib.pop(W14 + "paraId", None)
        # From the last to the first, so a text box comes before the paragraph it is anchored in.
        for i, element in reversed([*enumerate(self.document.element.iter(W + "p"))]):
            plan = self.plans.get(element)
            if not plan:
                continue
            if wrong := plan.check(original[i], saved[i]):
                raise ValueError(f"Word save refused in paragraph {i + 1}: {wrong}")
            # This change is right, so for the paragraph around it the text box is as it was.
            saved[i][:] = [deepcopy(child) for child in original[i]]
        return result

    def scope(self, before: Fields, after: Fields) -> tuple[set[str], set[str]]:
        selected = {
            f"paragraph {i}"
            for i, p in enumerate(self.document.element.iter(W + "p"), 1)
            if p in self.plans
        }
        generated = {
            key
            for key, value in self.planned.items()
            if key.startswith("paragraph ID ") and before.get(key) is None and value
        }
        return selected, generated

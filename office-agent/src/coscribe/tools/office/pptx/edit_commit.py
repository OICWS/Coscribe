"""An interactive PowerPoint tool call binds a private candidate to one file revision."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from typing import Any
from uuid import uuid4
from zipfile import ZipFile

from coscribe_pptx.slide_removal import Retired
from coscribe_pptx.verification import EditScope, VerificationError

from ....runtime import current_agent
from ..._document_commit import CommitFiles, SingleFileCommit
from ..._workspace import WorkspaceScope


def _check_diagram_owner(data: Any) -> None:
    from pptx.parts.slide import SlidePart

    # A copied slide may share a diagram part. Even a single relationship
    # can serve two shapes on one slide, so a part-level receipt is not enough.
    owners = (
        (part, rel.rId)
        for part in data.package.iter_parts()
        for rel in part.rels.values()
        if not rel.is_external and rel.target_part is data
    )
    first = next(owners, None)
    if first is not None and next(owners, None) is None:
        owner, rid = first
        if isinstance(owner, SlidePart) and owner.slide.element.xpath(".//@r:*").count(rid) == 1:
            return
    raise VerificationError("Cannot edit shared SmartArt data for only one shape.")


class DeckEdit(SingleFileCommit):
    def __init__(self, workspace: WorkspaceScope, path: str) -> None:
        from pptx import Presentation

        self.workspace = workspace
        self.path = path
        evidence = {
            "actor": current_agent.get(),
            "action": "pptx.edit",
            "operation_id": uuid4().hex,
        }
        super().__init__({}, evidence, lambda _: None)
        self.files = self.resolve()
        self.capture()
        data = self.files.target.read_bytes()
        if sha256(data).hexdigest() != self.evidence["base"]["source"]:
            raise ValueError(self.changed)
        self.original = BytesIO(data)
        self.prs = Presentation(self.original)
        self.scope = EditScope(self.prs)
        self.related: dict[str, bytes | None] = {}
        self.check_stage: Callable[[Path], None] | None = None
        # python-pptx renumbers parts on first access to .slides. Keep the
        # original member names even when the deck was previously reordered.
        for slide, name in zip(self.prs.slides, self.scope.slides, strict=True):
            slide.part.partname = type(slide.part.partname)("/" + name)

    def check_schema(self, part: Any, action: str, root: Any = None) -> None:
        """Refuse a fault this edit brings into a slide or theme, not one the deck had before."""
        from coscribe_ooxml import assert_ooxml_valid
        from pptx.oxml import parse_xml

        def before() -> Any:
            with ZipFile(self.original) as package:
                return parse_xml(package.read(str(part.partname).lstrip("/")))

        assert_ooxml_valid(part._element if root is None else root, action, before=before)

    def target_part(self, part: Any) -> None:
        """A theme, notes slide or SmartArt data part edited in place."""
        from pptx.opc.constants import CONTENT_TYPE as CT

        if part.content_type == CT.DML_DIAGRAM_DATA:
            _check_diagram_owner(part)
        name = str(part.partname).lstrip("/")
        self.scope.requested.add(name)
        self.related[name] = part.blob

    def retired_slides(self, retired: Retired) -> None:
        """What changed outside the slide list when slides were removed."""
        for part in retired.parts:
            name = str(part.partname).lstrip("/")
            if name not in self.scope.slides:
                self.scope.consequences.add(name)
                self.related[name] = part.blob
            self.relationships(part)
        for part, shape in retired.unlinked:
            number = self.scope.slides.get(str(part.partname).lstrip("/"))
            if number is not None:
                self.scope.unlinks(number, shape)

    def relationships(self, owner: Any) -> None:
        self.related[str(owner.partname.rels_uri).lstrip("/")] = (
            owner.rels.xml if owner.rels else None
        )

    @contextmanager
    def related_parts(self, owner: Any) -> Iterator[None]:
        """Bind parts gained or lost through this operation before the serializer runs."""
        package = self.prs.part.package
        before = set(package.iter_parts())
        yield
        self.relationships(owner)
        after = set(package.iter_parts())
        # Only newly reachable or unreferenced parts belong to this edit. In particular,
        # deleting a slide must protect images and charts still used by another slide.
        for part in before ^ after:
            self.related[str(part.partname).lstrip("/")] = part.blob if part in after else None
            if part.rels:
                self.related[str(part.partname.rels_uri).lstrip("/")] = (
                    part.rels.xml if part in after else None
                )
        if before != after:
            self.content_types(after)

    def content_types(self, parts: set[Any]) -> None:
        from lxml import etree
        from pptx.opc.serialized import _ContentTypesItem

        self.related["[Content_Types].xml"] = etree.tostring(_ContentTypesItem.xml_for(list(parts)))

    def plan_picture_page(self, index: int, rendered: Any) -> None:
        """A first insert can convert SVG into a section. Bind that page before serialization."""
        from pptx.opc.constants import RELATIONSHIP_TYPE as RT

        def destinations(part: Any) -> dict[str, tuple[str, str | bytes]]:
            return {
                rel.rId: (
                    rel.reltype,
                    rel.target_part.blob if rel.reltype == RT.IMAGE and not rel.is_external
                    else rel.target_ref,
                )
                for rel in part.rels.values()
            }

        slide = rendered.slides[index]
        if not slide.shapes or not hasattr(slide.shapes[-1], "image"):
            raise VerificationError("PowerPoint save refused, missing inserted picture")
        page = slide.part
        self.target_part(page)
        self.relationships(page)
        after = set(rendered.part.package.iter_parts())
        self.content_types(after)
        # The compiler numbers media by first use. A new image on page 1 can
        # renumber page 2's media, but it must never substitute a different image.
        before = {p.partname: p for p in self.prs.part.package.iter_parts()}
        after_names = {p.partname for p in after}
        for owner in after:
            if owner.partname.startswith("/ppt/media/") and owner.content_type.startswith("image/"):
                self.related[str(owner.partname).lstrip("/")] = owner.blob
            if owner == page or owner.partname not in before:
                continue
            old = before[owner.partname]
            if not any(rel.reltype == RT.IMAGE for rel in old.rels.values()):
                continue
            if destinations(old) != destinations(owner):
                raise VerificationError(
                    f"PowerPoint save refused, collateral relationship in {old.partname}"
                )
            self.relationships(owner)
            # Mixed formats can leave the old name unused. Retire it only after
            # the same owner and relationship ID still resolve to the same bytes.
            for rel in old.rels.values():
                if rel.reltype == RT.IMAGE and not rel.is_external:
                    name = rel.target_part.partname
                    if name.startswith("/ppt/media/") and name not in after_names:
                        self.related[str(name).lstrip("/")] = None

    def verify_picture_page(self, candidate: Path) -> dict[str, list[str]]:
        """The panel owns the version check and grouped publication of deck and page sources."""
        original = self.files.target.read_bytes()
        if sha256(original).hexdigest() != self.evidence["base"]["source"]:
            raise ValueError(self.changed)
        self.scope.consequences.update(self.related)
        return self.scope.verify(original, candidate.read_bytes(), self.related)

    def resolve(self) -> CommitFiles:
        target = self.workspace.resolve(self.path, write=True)
        return CommitFiles({"source": target}, target)

    def prepare(self, inputs: dict[str, BytesIO], stage: Path) -> dict[str, Any]:
        self.scope.consequences.update(self.related)
        planned = self.related.copy()
        if "slide list" in self.scope.requested:
            planned[str(self.prs.part.partname).lstrip("/")] = self.prs.part.blob
        for slide in self.prs.slides:
            name = str(slide.part.partname).lstrip("/")
            if name in self.scope.slides:
                planned[name] = slide.part.blob
        self.prs.save(str(stage))
        if self.check_stage is not None:
            self.check_stage(stage)
        candidate = stage.read_bytes()
        self.checked = sha256(candidate).digest()
        return {"receipt": self.scope.verify(inputs["source"].getvalue(), candidate, planned)}

    def valid(self, data: BytesIO, report: dict[str, Any]) -> bool:
        return sha256(data.getbuffer()).digest() == self.checked

"""An interactive PowerPoint tool call binds a private candidate to one file revision."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from typing import Any
from uuid import uuid4

from coscribe_pptx.verification import EditScope

from ....runtime import current_agent
from ..._document_commit import CommitFiles, SingleFileCommit
from ..._workspace import WorkspaceScope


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
        self.prs = Presentation(BytesIO(data))
        self.scope = EditScope(self.prs)
        self.related: dict[str, bytes | None] = {}
        # python-pptx renumbers parts on first access to .slides. Keep the
        # original member names even when the deck was previously reordered.
        for slide, name in zip(self.prs.slides, self.scope.slides, strict=True):
            slide.part.partname = type(slide.part.partname)("/" + name)

    def relationships(self, owner: Any) -> None:
        self.related[str(owner.partname.rels_uri).lstrip("/")] = (
            owner.rels.xml if owner.rels else None
        )

    @contextmanager
    def related_parts(self, owner: Any) -> Iterator[None]:
        """Bind parts gained or lost through this operation before the serializer runs."""
        from lxml import etree
        from pptx.opc.serialized import _ContentTypesItem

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
            self.related["[Content_Types].xml"] = etree.tostring(
                _ContentTypesItem.xml_for(list(after))
            )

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
        candidate = stage.read_bytes()
        self.checked = sha256(candidate).digest()
        return {"receipt": self.scope.verify(inputs["source"].getvalue(), candidate, planned)}

    def valid(self, data: BytesIO, report: dict[str, Any]) -> bool:
        return sha256(data.getbuffer()).digest() == self.checked

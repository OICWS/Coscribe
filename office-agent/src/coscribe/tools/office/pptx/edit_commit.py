"""An interactive PowerPoint tool call binds a private candidate to one file revision."""

from __future__ import annotations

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
        # python-pptx renumbers parts on first access to .slides. Keep the
        # original member names even when the deck was previously reordered.
        for slide, name in zip(self.prs.slides, self.scope.slides, strict=True):
            slide.part.partname = type(slide.part.partname)("/" + name)

    def resolve(self) -> CommitFiles:
        target = self.workspace.resolve(self.path, write=True)
        return CommitFiles({"source": target}, target)

    def prepare(self, inputs: dict[str, BytesIO], stage: Path) -> dict[str, Any]:
        planned = {
            name: slide.part.blob
            for name, slide in zip(self.scope.slides, self.prs.slides, strict=True)
        }
        self.prs.save(str(stage))
        candidate = stage.read_bytes()
        self.checked = sha256(candidate).digest()
        return {"receipt": self.scope.verify(inputs["source"].getvalue(), candidate, planned)}

    def valid(self, data: BytesIO, report: dict[str, Any]) -> bool:
        return sha256(data.getbuffer()).digest() == self.checked

"""Check Word paragraph edits against the package that would be published (0084)."""

from __future__ import annotations

import hashlib
from io import BytesIO
from pathlib import Path
from typing import Any
from uuid import uuid4

from coscribe_docx import body_fields, compare_fields, differences

from ....runtime import current_agent
from ..._document_commit import CommitFiles, SingleFileCommit
from ..._native_docx_tracks._constants import W
from ._xml import _locate_paragraph, _TrackedDocxHost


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
        expected = body_fields(self.document.part.blob)
        self.document.save(str(stage))
        data = stage.read_bytes()
        self.checked = hashlib.sha256(data).digest()
        before, after = compare_fields(
            self.original, data, str(self.document.part.partname).lstrip("/")
        )
        generated = {
            key
            for key, value in expected.items()
            if key.startswith("paragraph ID ") and before.get(key) is None and value
        }
        report = differences(before, after, selected, generated)
        collateral = set(report.collateral)
        # A serializer may also change the requested paragraph or drop the edit.
        collateral.update(k for k in selected | generated if expected.get(k) != after.get(k))
        if collateral:
            raise ValueError(
                "Word save refused, collateral changes to " + ", ".join(sorted(collateral)[:12])
            )
        return {
            "receipt": {
                "requested": report.requested,
                "allowed_consequences": report.allowed,
                "collateral": [],
            }
        }

    def valid(self, data: BytesIO, report: dict[str, Any]) -> bool:
        return hashlib.sha256(data.getbuffer()).digest() == self.checked

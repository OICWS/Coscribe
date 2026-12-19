"""Bind one scheduled EditPdf insertion to its authorized files and PDF checks."""

from __future__ import annotations

from collections.abc import Callable
from contextvars import ContextVar
from functools import wraps
from io import BytesIO
from pathlib import Path
from typing import Any

from ..._document_commit import CommitFiles, SingleFileCommit
from ..._workspace import WorkspaceScope
from .verified import checked_edit

_active: ContextVar[ApprovedInsert | None] = ContextVar("approved_pdf", default=None)


class ApprovedInsert(SingleFileCommit):
    changed = "PDF conflict: the approved files changed. Review them and start a new run."
    unknown = (
        "Recovery required: could not verify the PDF insertion. Inspect the file before a new run."
    )

    def __init__(
        self,
        scope: Callable[[], WorkspaceScope],
        args: dict[str, Any],
        evidence: dict[str, Any],
        persist: Callable[[dict[str, Any]], None],
    ) -> None:
        super().__init__(args, evidence, persist)
        self.scope = scope

    def resolve(self) -> CommitFiles:
        scope = self.scope()
        name = self.args["path"]
        return CommitFiles(
            {"source": scope.resolve(name), "insert": scope.resolve(self.args["ops"][0]["from"])},
            scope.resolve(self.args.get("save_as") or name, write=True),
        )

    def wrap(self, tool: Callable[..., Any]) -> Callable[..., Any]:
        @wraps(tool)
        def call(**args: Any) -> Any:
            if args != self.args:
                raise ValueError(self.changed)
            token = _active.set(self)
            try:
                return tool(**args)
            finally:
                _active.reset(token)

        return call

    def apply(self, source: Path, target: Path, insert: Path) -> dict[str, Any]:
        return self.commit(CommitFiles({"source": source, "insert": insert}, target))

    def prepare(self, inputs: dict[str, BytesIO], stage: Path) -> dict[str, Any]:
        return checked_edit(
            inputs["source"],
            stage,
            self.args["ops"],
            lambda _: BytesIO(inputs["insert"].getvalue()),
        )

    def valid(self, data: BytesIO, report: dict[str, Any]) -> bool:
        from pypdf import PdfReader

        pages: int = report["pages"]
        return len(PdfReader(data).pages) == pages

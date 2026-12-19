"""Check the private PDF against the operation's inputs before the shared commit."""

from __future__ import annotations

from collections.abc import Callable
from io import BytesIO
from pathlib import Path
from typing import Any
from uuid import uuid4

from coscribe_pdf import Scope, Snapshot, differences, snapshot

from ....runtime import current_agent
from ..._document_commit import CommitFiles, SingleFileCommit
from ..._revisions import WholeFileWrite
from ..._workspace import WorkspaceScope
from . import edit


def _layout(
    source: bytes, ops: list[dict[str, Any]], resolve: Callable[[str], BytesIO], repair: bool
) -> tuple[Snapshot, list[str], list[str]]:
    """Project original positions and navigation without reading the candidate's page tree."""
    from pypdf import PdfReader, PdfWriter

    page_ops = [op for op in ops if op["op"] in ("move", "delete", "keep", "insert")]
    if not page_ops and not repair:
        return snapshot(source), [], []
    writer = PdfWriter(clone_from=PdfReader(BytesIO(source)))
    order = list(writer.pages)
    original = list(map(id, order))
    for op in page_ops:
        order = edit._reordered(order, op, resolve)
    requested = []
    allowed = []
    if list(map(id, order)) != original:
        requested.append("page order (" + ", ".join(op["op"] for op in page_ops) + ")")
        extract = any(op["op"] == "keep" for op in page_ops)
        if extract or any(op["op"] == "delete" for op in page_ops):
            edit._prune_deleted_widgets(writer, order)
            edit.keep_navigation(writer, order, extract=extract)
        for i in reversed(range(len(writer.pages))):
            writer.remove_page(i)
        for page in order:
            writer.add_page(page)
    if repair and edit.repair_text(writer):
        allowed.append("repaired font maps")
    planned = BytesIO()
    writer.write(planned)
    expected = snapshot(planned.getvalue())
    if page_ops:
        prior = snapshot(source)
        if prior.fields != expected.fields:
            allowed.append("form fields after page selection")
        if prior.outlines != expected.outlines or prior.destinations != expected.destinations:
            allowed.append("navigation after page selection")
    return expected, requested, allowed


def checked_edit(
    source: BytesIO, stage: Path, ops: list[dict[str, Any]], resolve: Callable[[str], BytesIO]
) -> dict[str, Any]:
    original = source.getvalue()
    result = edit.apply_edits(source, stage, ops, resolve)
    planned, requested, allowed = _layout(
        original, ops, resolve, result["fonts_whose_text_was_repaired"]
    )
    pages = {
        i + 1
        for op in ops
        if op["op"] == "running_text"
        for i in edit.page_numbers(op.get("pages", ""), len(planned.pages))
    }
    properties = {
        edit._PROPERTIES[key] for op in ops if op["op"] == "properties" for key in op if key != "op"
    }
    # Automatic renumbering and copied headers report exactly the pages they touched.
    generated = {
        n
        for text in result.get("running_text", [])
        for n in text["changed"] + text["copied_to"]
        if n not in pages
    }
    scope = Scope(pages=frozenset(pages | generated), properties=frozenset(properties))
    after = snapshot(stage.read_bytes())
    report = differences(planned, after, scope)
    if report.collateral:
        raise ValueError(
            "PDF save refused, collateral changes to " + ", ".join(report.collateral[:12])
        )
    for name in report.requested:
        if name in {f"page {n}" for n in generated}:
            allowed.append(name)
        else:
            requested.append(name)
    result["receipt"] = {
        "requested": requested,
        "allowed_consequences": allowed,
        "collateral": [],
        "unverified": report.unverified,
        "unchanged": report.unchanged,
    }
    return result


class PdfEdit(SingleFileCommit):
    changed = "PDF changed since it was read. Read it again to check pages."

    def __init__(
        self, scope: WorkspaceScope, path: str, save_as: str, ops: list[dict[str, Any]]
    ) -> None:
        self.scope = scope
        args = {"path": path, "save_as": save_as, "ops": ops}
        evidence = {"operation_id": uuid4().hex, "actor": current_agent.get(), "action": "EditPdf"}
        super().__init__(args, evidence, lambda _: None)
        self.files = self.resolve()
        self.capture()

    def resolve(self) -> CommitFiles:
        target = self.scope.resolve(self.args["save_as"] or self.args["path"], write=True)
        inputs = {"source": self.scope.resolve(self.args["path"])}
        for op in self.args["ops"]:
            if op.get("op") == "insert" and "from" in op:
                inputs["insert:" + str(op["from"])] = self.scope.resolve(str(op["from"]))
        return CommitFiles(inputs, target)

    def prepare(self, inputs: dict[str, BytesIO], stage: Path) -> dict[str, Any]:
        return checked_edit(
            inputs["source"],
            stage,
            self.args["ops"],
            lambda path: BytesIO(inputs["insert:" + path].getvalue()),
        )

    def valid(self, data: BytesIO, report: dict[str, Any]) -> bool:
        from pypdf import PdfReader

        return len(PdfReader(data).pages) == report["pages"]


class PdfWrite(WholeFileWrite):
    def prepare(self, inputs: dict[str, BytesIO], stage: Path) -> dict[str, Any]:
        from pypdf import PdfReader

        stage.write_bytes(self.package.getvalue())
        if "previous" not in inputs:
            return {}
        return {
            "receipt": {
                "requested": ["whole file replacement"],
                "previous_pages": len(PdfReader(inputs["previous"]).pages),
                "allowed_consequences": [],
                "collateral": [],
            }
        }

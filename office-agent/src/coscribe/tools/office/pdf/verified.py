"""Check the private PDF against the operation's inputs before the shared commit."""

from __future__ import annotations

from collections.abc import Callable
from hashlib import sha256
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
from .navigation import keep_navigation, pin_inserted_links
from .running_text import page_label, running_header
from .tags import prune_tags


def _check_inserted_widgets(order: list[Any], original_pages: set[int]) -> None:
    # add_page copies widget annotations, not the source document's AcroForm field tree.
    for page in order:
        if id(page) not in original_pages and any(
            ref.get_object().get("/Subtype") == "/Widget" for ref in page.annotations or []
        ):
            raise ValueError(
                "PDF save refused: an inserted page has form controls that cannot be "
                "preserved as working fields. Insert pages without form controls instead."
            )


def _layout(
    source: bytes,
    ops: list[dict[str, Any]],
    resolve: Callable[[str], BytesIO],
    repair: bool,
    *,
    include_running: bool = False,
) -> tuple[Snapshot, list[str], list[str]]:
    """Project original positions and navigation without reading the candidate's page tree."""
    from pypdf import PdfReader, PdfWriter

    page_ops = [op for op in ops if op["op"] in ("move", "delete", "keep", "insert")]
    running = [
        (i, op) for i, op in enumerate(ops) if include_running and op["op"] == "running_text"
    ]
    if not page_ops and not repair and not running:
        return snapshot(source), [], []
    writer = PdfWriter(clone_from=PdfReader(BytesIO(source)))
    order = list(writer.pages)
    original = list(map(id, order))
    renumber = all(op.get("renumber", op["op"] != "keep") is not False for op in page_ops)
    explicit = any("{n}" in str(op.get("text", "")) for op in ops if op["op"] == "running_text")
    label = page_label(writer) if page_ops and renumber and not explicit else None
    header = running_header(writer) if any(op["op"] == "copy_header" for op in ops) else None
    for op in page_ops:
        order = edit._reordered(order, op, resolve)
    pin_inserted_links(writer, order)
    if any(op["op"] == "insert" for op in page_ops):
        _check_inserted_widgets(order, set(original))
    requested = []
    allowed: list[str] = []
    reordered = list(map(id, order)) != original
    if reordered:
        requested.append("page order (" + ", ".join(op["op"] for op in page_ops) + ")")
    if reordered or running:
        extract = any(op["op"] == "keep" for op in page_ops)
        if extract or any(op["op"] == "delete" for op in page_ops):
            edit._prune_deleted_widgets(writer, order)
            keep_navigation(writer, order, extract=extract)
        prune_tags(writer, order)
        kept = set(map(id, order))
        for i in reversed(range(len(writer.pages))):
            writer.remove_page(i, clean=extract and id(writer.pages[i]) not in kept)
        for page in order:
            writer.add_page(page)
        # Predict generated labels and headers from the inputs. A renderer's
        # report of extra pages changed cannot enlarge an explicit scope.
        for text in edit._running_edits(writer, running, order, original, label, header):
            allowed.extend(f"running text on page {n}" for n in text["changed"] + text["copied_to"])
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


class CheckedPdfEdit(SingleFileCommit):
    checked: bytes | None = None

    def valid(self, data: BytesIO, report: dict[str, Any]) -> bool:
        from pypdf import PdfReader

        # During recovery SingleFileCommit checks the durable expected digest.
        if self.checked is not None and sha256(data.getbuffer()).digest() != self.checked:
            return False
        pages: int = report["pages"]
        return len(PdfReader(data).pages) == pages

    def checked_edit(
        self,
        source: BytesIO,
        stage: Path,
        ops: list[dict[str, Any]],
        resolve: Callable[[str], BytesIO],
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
            edit._PROPERTIES[key]
            for op in ops
            if op["op"] == "properties"
            for key in op
            if key != "op"
        }
        scope = Scope(pages=frozenset(pages), properties=frozenset(properties))
        # pypdf writes the file open. Say so, because the owner may have locked it on purpose.
        unlocked = "/Encrypt" in snapshot(original).catalog
        planned.catalog.pop("/Encrypt", None)
        data = stage.read_bytes()
        after = snapshot(data)
        self.checked = sha256(data).digest()
        report = differences(planned, after, scope)
        if report.collateral:
            raise ValueError(
                "PDF save refused, collateral changes to " + ", ".join(report.collateral[:12])
            )
        # A running label authorizes only its planned paint. Replay it on a fresh
        # copy of the declared inputs and compare the entire stream and resources.
        # An uncertain order prevents pairing pages by index in the first place.
        if pages and "page order" not in report.unverified:
            expected, _, _ = _layout(
                original,
                ops,
                resolve,
                result["fonts_whose_text_was_repaired"],
                include_running=True,
            )
            for n in sorted(pages):
                if expected.pages[n - 1].paint != after.pages[n - 1].paint:
                    raise ValueError(f"PDF save refused, collateral changes to paint on page {n}")
        if "page order" in report.unverified:
            warning = "Page order was not verified. Check the order before using this PDF."
            if pages:
                warning += " Other content on the running-text pages was not verified."
            result["note"] = f"{result.get('note', '')} {warning}".strip()
        requested.extend(report.requested)
        result["receipt"] = {
            "requested": requested,
            "allowed_consequences": allowed,
            "collateral": [],
            "unverified": report.unverified,
            "unchanged": report.unchanged,
        }
        if unlocked:
            result["receipt"]["not_kept"] = ["encryption and the owner's permissions"]
        return result


class PdfEdit(CheckedPdfEdit):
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
        return self.checked_edit(
            inputs["source"],
            stage,
            self.args["ops"],
            lambda path: BytesIO(inputs["insert:" + path].getvalue()),
        )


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

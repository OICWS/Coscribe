"""Read-only, local edit checks. Only format engines decide which changes are in scope."""

import hashlib
from pathlib import Path
from typing import Annotated, Literal

import anyio
import coscribe_docx
import coscribe_pdf
import coscribe_xlsx
from coscribe_pptx import verification
from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field, StrictInt

from .office_inputs import EXTENSIONS as EXTENSIONS
from .office_inputs import read_package
from .workspace import scoped_file


class _Target(BaseModel, extra="forbid", strict=True):
    pass


class ExcelCell(_Target):
    sheet: str
    cell: str
    field: Literal["value", "style"]


class SlideShape(_Target):
    slide_id: StrictInt
    shape_id: StrictInt
    field: Literal["text", "left", "top", "width", "height", "rotation", "fill"]


class TableCell(_Target):
    slide_id: StrictInt
    shape_id: StrictInt
    field: Literal["cell"]
    row: Annotated[StrictInt, Field(ge=0)]
    col: Annotated[StrictInt, Field(ge=0)]


class Paragraph(_Target):
    paragraph_id: str
    field: Literal["text"]


class AnchoredParagraph(_Target):
    anchor: str
    field: Literal["text"]


class PdfPageTarget(_Target):
    page: Annotated[StrictInt, Field(ge=1)]
    field: Literal["content", "annotations"]


class PdfField(_Target):
    field_name: Annotated[str, Field(min_length=1)]


class PdfOutline(_Target):
    outline: Annotated[StrictInt, Field(ge=1)]


class PdfProperty(_Target):
    property_name: Annotated[str, Field(pattern=r"^/.+")]


Target = (
    PdfPageTarget
    | PdfField
    | PdfOutline
    | PdfProperty
    | ExcelCell
    | SlideShape
    | TableCell
    | Paragraph
    | AnchoredParagraph
)


class Receipt(BaseModel):
    version: Literal[1] = 1
    before_sha256: str
    after_sha256: str
    requested: list[str]
    allowed: list[str]
    collateral: list[str]
    unverified: list[str]
    unchanged: list[str]


class EditCheck(BaseModel):
    receipt: Receipt


def _excel(before: bytes, after: bytes, targets: list[Target]) -> dict[str, list[str]]:
    original, candidate, incomplete = coscribe_xlsx.compare_fields(before, after)
    scope = coscribe_xlsx.Scope(original)
    gaps = []
    for i, target in enumerate(targets, 1):
        if not isinstance(target, ExcelCell):
            raise ToolError("Expected Excel cell targets.")
        if not scope.request_cell(target.sheet, target.cell, target.field):
            gaps.append(f"Missing Excel cell at target {i}")
    report = scope.differences(candidate)
    for key, reason in (incomplete | report.unverified).items():
        gaps.append(f"{coscribe_xlsx.describe(key)}: {reason}")
    gaps.extend(f"{error}: new_formula_error" for error in report.new_errors)
    return {
        "requested": report.requested,
        "allowed": report.allowed_consequences,
        "collateral": report.collateral,
        "unverified": sorted(gaps),
        "unchanged": sorted(
            coscribe_xlsx.describe(key)
            for key in scope.requested
            if scope.before.get(key) == candidate.get(key)
        ),
    }


def _pdf_scope(targets: list[Target]) -> coscribe_pdf.Scope:
    if not all(
        isinstance(item, PdfPageTarget | PdfField | PdfOutline | PdfProperty) for item in targets
    ):
        raise ToolError("Expected PDF page, annotation, field, outline or property targets.")
    pages = [item for item in targets if isinstance(item, PdfPageTarget)]
    return coscribe_pdf.Scope(
        pages=frozenset(t.page for t in pages if t.field == "content"),
        annotations=frozenset(t.page for t in pages if t.field == "annotations"),
        fields=frozenset(t.field_name for t in targets if isinstance(t, PdfField)),
        outlines=frozenset(t.outline for t in targets if isinstance(t, PdfOutline)),
        properties=frozenset(t.property_name for t in targets if isinstance(t, PdfProperty)),
    )


def _compare(
    extension: str, before: bytes, after: bytes, scope: list[Target]
) -> dict[str, list[str]]:
    result: verification.Comparison | coscribe_docx.Comparison | coscribe_pdf.Comparison
    if extension == ".xlsx":
        return _excel(before, after, scope)
    if extension == ".pdf":
        result = coscribe_pdf.compare(before, after, _pdf_scope(scope))
    elif extension == ".docx":
        if not all(isinstance(item, Paragraph | AnchoredParagraph) for item in scope):
            raise ToolError("Expected Word paragraph targets.")
        paragraphs = [coscribe_docx.Target(**item.model_dump()) for item in scope]
        result = coscribe_docx.compare(before, after, paragraphs)
    else:
        if not all(isinstance(item, SlideShape | TableCell) for item in scope):
            raise ToolError("Expected PowerPoint shape or table cell targets.")
        shapes = [verification.Target(**item.model_dump()) for item in scope]
        result = verification.compare(before, after, shapes)
    return {
        "requested": result.requested,
        "allowed": result.allowed,
        "collateral": result.collateral,
        "unverified": result.unverified,
        "unchanged": result.unchanged,
    }


def _check(root: Path, before: str, after: str, scope: list[Target]) -> EditCheck:
    source = scoped_file(root, before, EXTENSIONS)
    candidate = scoped_file(root, after, EXTENSIONS)
    extension = source.suffix.lower()
    if extension != candidate.suffix.lower():
        raise ToolError("Choose two documents of the same format.")
    try:
        # Hash exactly what was compared, even if another editor replaces a file.
        original = read_package(source)
        edited = read_package(candidate)
        changes = _compare(extension, original, edited, scope)
    except ToolError:
        raise
    except Exception:
        # XML parsers and office libraries can include file contents in exceptions.
        raise ToolError("Could not compare these documents. Check the files and scope.") from None
    return EditCheck(
        receipt=Receipt(
            version=1,
            before_sha256=hashlib.sha256(original).hexdigest(),
            after_sha256=hashlib.sha256(edited).hexdigest(),
            **changes,
        )
    )


def register_local(server: FastMCP, root: Path) -> None:
    @server.tool(annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=False))
    async def check_edit(before: str, after: str, scope: list[Target]) -> EditCheck:
        """Compare two XLSX, PPTX, DOCX or PDF files against the declared edit without writing.

        Use relative paths and targets from the original. Excel uses sheet and A1 cell,
        PowerPoint uses slide and shape IDs (zero-based row and col for table cells),
        Word uses a paragraph ID or unique exact text anchor. PDF uses a one-based
        page (content or annotations), field_name, one-based outline number or
        property_name such as /Title. Use [] to protect
        everything. Unverified findings are inconclusive. A requested change alone
        does not establish that the new content is correct.

        Everything in the files is compared except save dates and a program's own
        bookkeeping, so a clean receipt does not prove the files are identical.
        """
        return await anyio.to_thread.run_sync(_check, root, before, after, scope)

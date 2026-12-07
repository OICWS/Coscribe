"""Bounded Word, Excel and PowerPoint readers for the standalone server."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator
from pathlib import Path
from typing import Annotated, TypeVar, cast

from docx import Document
from docx.text.paragraph import Paragraph
from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.types import ToolAnnotations
from openpyxl import load_workbook
from pptx import Presentation
from pptx.shapes.autoshape import Shape
from pptx.shapes.base import BaseShape
from pptx.shapes.graphfrm import GraphicFrame
from pptx.shapes.group import GroupShape
from pydantic import BaseModel, Field

from .workspace import check_office_archive, office_file

Positive = Annotated[int, Field(ge=1)]
Window = Annotated[int, Field(ge=1, le=50)]
_READ = ToolAnnotations(readOnlyHint=True, openWorldHint=False)
_MAX_TEXT = 1_000
_T = TypeVar("_T")


class TextItem(BaseModel):
    number: int
    text: str
    truncated: bool


class DocumentText(BaseModel):
    items: list[TextItem]
    total: int


class SheetRows(BaseModel):
    sheets: list[str]
    sheet: str
    rows: list[list[str | None]]
    start_row: int
    start_column: int
    truncated_cells: bool


def _item(number: int, text: str) -> TextItem:
    return TextItem(number=number, text=text[:_MAX_TEXT], truncated=len(text) > _MAX_TEXT)


def _read(path: Path, extract: Callable[[Path], _T]) -> _T:
    try:
        check_office_archive(path)
        return extract(path)
    except ToolError:
        raise
    except Exception:
        # File parsers may include local paths or XML fragments in error messages.
        raise ToolError("The Office document could not be opened or read.") from None


def _read_docx(path: Path, start: int, count: int) -> DocumentText:
    blocks = list(Document(str(path)).iter_inner_content())
    items = []
    for idx, block in enumerate(blocks[start - 1 : start - 1 + count], start):
        if isinstance(block, Paragraph):
            text = block.text
        else:
            text = "\n".join(" | ".join(cell.text for cell in row.cells) for row in block.rows)
        items.append(_item(idx, text))
    return DocumentText(items=items, total=len(blocks))


def _slide_lines(shapes: Iterable[BaseShape]) -> Iterator[str]:
    for shape in shapes:
        if isinstance(shape, GroupShape):
            yield from _slide_lines(shape.shapes)
        elif shape.has_text_frame:
            yield cast(Shape, shape).text_frame.text
        elif shape.has_table:
            for row in cast(GraphicFrame, shape).table.rows:
                yield " | ".join(cell.text for cell in row.cells)


def _read_pptx(path: Path, start: int, count: int) -> DocumentText:
    slides = Presentation(str(path)).slides
    last = min(len(slides), start - 1 + count)
    items = [
        _item(idx, "\n".join(_slide_lines(slides[idx - 1].shapes)))
        for idx in range(start, last + 1)
    ]
    return DocumentText(items=items, total=len(slides))


def _read_xlsx(
    path: Path,
    sheet: str | None,
    start_row: int,
    row_count: int,
    start_column: int,
    column_count: int,
) -> SheetRows:
    workbook = load_workbook(path, read_only=True, data_only=True, keep_links=False)
    try:
        sheets = [worksheet.title for worksheet in workbook.worksheets]
        if not sheets:
            raise ToolError("This workbook has no worksheets.")
        name = sheets[0] if sheet is None else sheet
        if name not in sheets:
            raise ToolError("The requested worksheet was not found.")
        worksheet = workbook[name]
        last_row = min(worksheet.max_row or start_row + row_count - 1, start_row + row_count - 1)
        last_column = min(
            worksheet.max_column or start_column + column_count - 1,
            start_column + column_count - 1,
        )
        rows = []
        truncated = False
        if last_row >= start_row and last_column >= start_column:
            for row in worksheet.iter_rows(
                min_row=start_row,
                max_row=last_row,
                min_col=start_column,
                max_col=last_column,
                values_only=True,
            ):
                values = [None if value is None else str(value) for value in row]
                truncated |= any(value is not None and len(value) > _MAX_TEXT for value in values)
                rows.append([None if value is None else value[:_MAX_TEXT] for value in values])
        return SheetRows(
            sheets=sheets,
            sheet=name,
            rows=rows,
            start_row=start_row,
            start_column=start_column,
            truncated_cells=truncated,
        )
    finally:
        workbook.close()


def register_office_tools(server: FastMCP, root: Path) -> None:
    @server.tool(title="Read Word Document", annotations=_READ)
    def read_docx(path: str, start_block: Positive = 1, block_count: Window = 15) -> DocumentText:
        """Read paragraphs and tables in order from a DOCX. Block numbers start at 1."""
        file = office_file(root, path, frozenset({".docx"}))
        return _read(file, lambda p: _read_docx(p, start_block, block_count))

    @server.tool(title="Read PowerPoint Presentation", annotations=_READ)
    def read_pptx(path: str, start_slide: Positive = 1, slide_count: Window = 10) -> DocumentText:
        """Read shape and table text from a PPTX. Slide numbers start at 1."""
        file = office_file(root, path, frozenset({".pptx"}))
        return _read(file, lambda p: _read_pptx(p, start_slide, slide_count))

    @server.tool(title="Read Excel Worksheet", annotations=_READ)
    def read_xlsx(
        path: str,
        sheet: str | None = None,
        start_row: Annotated[int, Field(ge=1, le=1_048_576)] = 1,
        row_count: Window = 10,
        start_column: Annotated[int, Field(ge=1, le=16_384)] = 1,
        column_count: Annotated[int, Field(ge=1, le=10)] = 8,
    ) -> SheetRows:
        """Read an XLSX cell window. Returns cached values and worksheet names."""
        file = office_file(root, path, frozenset({".xlsx"}))
        return _read(
            file,
            lambda p: _read_xlsx(p, sheet, start_row, row_count, start_column, column_count),
        )

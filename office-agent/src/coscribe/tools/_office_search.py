"""Find text in workspace Office files without converting or writing the files."""

from __future__ import annotations

import logging
import os
import re
from collections.abc import Callable, Generator, Iterator, Mapping
from pathlib import Path
from typing import Any
from zipfile import BadZipFile, ZipFile

from ..runtime import tool_metadata
from ._workspace import WorkspaceScope

logger = logging.getLogger(__name__)

_FORMATS = frozenset({".docx", ".xlsx", ".pptx", ".pdf"})
_MAX_FILES = 100
_MAX_MATCHES = 50
_MAX_BYTES = 25 * 1024 * 1024
_MAX_PACKAGE_BYTES = 100 * 1024 * 1024
_MAX_ITEMS = 30_000
_MAX_PDF_PAGES = 100
_SKIP_DIRS = frozenset({".git", ".venv", "node_modules", "__pycache__"})
Item = tuple[Mapping[str, str | int], str]


def _word(path: Path) -> Generator[Item, None, None]:
    from docx import Document
    from docx.text.paragraph import Paragraph

    document = Document(str(path))
    paragraph = table = 0
    for block in document.iter_inner_content():
        if isinstance(block, Paragraph):
            paragraph += 1
            yield {"paragraph": paragraph}, block.text
        else:
            table += 1
            for row, cells in enumerate(block.rows, 1):
                for column, cell in enumerate(cells.cells, 1):
                    yield {"table": table, "row": row, "column": column}, cell.text


def _excel(path: Path) -> Generator[Item, None, None]:
    from openpyxl import load_workbook
    from openpyxl.utils import get_column_letter

    book = load_workbook(path, read_only=True, data_only=True, keep_links=False)
    try:
        for sheet in book.worksheets:
            for row, cells in enumerate(sheet.iter_rows(values_only=True), 1):
                for column, value in enumerate(cells, 1):
                    location = {"sheet": sheet.title, "cell": f"{get_column_letter(column)}{row}"}
                    yield location, "" if value is None else str(value)
    finally:
        book.close()


def _shape_text(shapes: Any) -> Iterator[str]:
    for shape in shapes:
        if shape.has_text_frame:
            yield from (paragraph.text for paragraph in shape.text_frame.paragraphs)
        if shape.has_table:
            yield from (cell.text for row in shape.table.rows for cell in row.cells)
        if hasattr(shape, "shapes"):
            yield from _shape_text(shape.shapes)


def _slides(path: Path) -> Generator[Item, None, None]:
    from pptx import Presentation

    for number, slide in enumerate(Presentation(str(path)).slides, 1):
        for text in _shape_text(slide.shapes):
            yield {"slide": number}, text


def _pdf(path: Path) -> Generator[Item, None, None]:
    from .office.pdf import pdf_page_texts

    for number, text in pdf_page_texts(path, end_page=_MAX_PDF_PAGES + 1):
        yield {"page": number}, text


def _candidates(base: Path, pattern: str) -> Iterator[Path]:
    if base.is_file():
        yield base
        return
    for folder, dirs, names in os.walk(base):
        dirs[:] = sorted(d for d in dirs if d not in _SKIP_DIRS)
        for name in sorted(names):
            candidate = Path(folder) / name
            if candidate.match(pattern):
                yield candidate


def _snippet(text: str, start: int, end: int) -> str:
    start = max(0, start - 65)
    end += 115
    return ("…" if start else "") + text[start:end] + ("…" if end < len(text) else "")


def _scan(path: Path, query: re.Pattern[str], remaining: int) -> tuple[list[dict[str, Any]], bool]:
    suffix = path.suffix.lower()
    if path.stat().st_size > _MAX_BYTES:
        return [], True
    if suffix != ".pdf":
        with ZipFile(path) as archive:
            if sum(item.file_size for item in archive.infolist()) > _MAX_PACKAGE_BYTES:
                return [], True
    readers = {".docx": _word, ".xlsx": _excel, ".pptx": _slides, ".pdf": _pdf}
    found: list[dict[str, Any]] = []
    items = readers[suffix](path)
    limited = False
    try:
        for index, (location, text) in enumerate(items):
            if index >= (_MAX_PDF_PAGES if suffix == ".pdf" else _MAX_ITEMS):
                limited = True
                break
            hit = query.search(text)
            if hit is None:
                continue
            if len(found) >= remaining:
                limited = True
                break
            found.append({**location, "text": _snippet(text, *hit.span())})
    finally:
        items.close()
    return found, limited


def search_office(scope: WorkspaceScope, query: str, path: str, pattern: str) -> dict[str, Any]:
    from docx.opc.exceptions import PackageNotFoundError as WordPackageNotFound
    from lxml.etree import LxmlError
    from openpyxl.utils.exceptions import InvalidFileException
    from pptx.exc import PackageNotFoundError as PresentationPackageNotFound
    from pypdfium2 import PdfiumError

    base = scope.resolve(path)
    query = query.strip()
    if not query or len(query) > 250:
        raise ValueError("Enter a search term of 1 to 250 characters.")
    if not base.exists():
        raise ValueError(f"No file or folder at {path!r}.")
    needle = re.compile(re.escape(query), re.IGNORECASE)
    matches: list[dict[str, Any]] = []
    skipped: list[str] = []
    checked: set[Path] = set()
    truncated = False
    for candidate in _candidates(base, pattern):
        if candidate.suffix.lower() not in _FORMATS:
            continue
        try:
            item = scope.resolve(str(candidate))
        except (OSError, ValueError):
            continue
        if not item.is_file() or item.suffix.lower() not in _FORMATS or item in checked:
            continue
        if len(checked) >= _MAX_FILES or len(matches) >= _MAX_MATCHES:
            truncated = True
            break
        checked.add(item)
        location = str(item)
        if item.is_relative_to(scope.root):
            location = item.relative_to(scope.root).as_posix()
        try:
            found, limited = _scan(item, needle, _MAX_MATCHES - len(matches))
        except (
            OSError,
            ValueError,
            KeyError,
            TypeError,
            RuntimeError,
            BadZipFile,
            LxmlError,
            WordPackageNotFound,
            InvalidFileException,
            PresentationPackageNotFound,
            PdfiumError,
        ):
            logger.debug("Could not search %s", location, exc_info=True)
            skipped.append(location)
            continue
        matches.extend({"path": location, **match} for match in found)
        truncated |= limited
    return {
        "matches": matches,
        "files_scanned": len(checked),
        "skipped": skipped,
        "truncated": truncated,
    }


def build_office_search_tool(scope: WorkspaceScope) -> Callable[..., Any]:
    def search_documents(query: str, path: str = ".", pattern: str = "*") -> dict[str, Any]:
        """Find text in DOCX, XLSX, PPTX, and PDF by file and location.

        Returns snippets with Word paragraph or table coordinates, Excel sheet and cell,
        PowerPoint slide, or PDF page. Searches saved Excel values and searchable PDF text.
        Check skipped and truncated, and narrow the folder or filename pattern if needed.

        Args:
            query: case-insensitive literal text to find
            path: file or folder in the workspace or an allowed absolute path
            pattern: optional filename glob, such as "*.docx", for a folder search
        """
        return search_office(scope, query, path, pattern)

    return tool_metadata(
        search_documents, name="SearchDocuments", risk_category="READ", category="documents"
    )

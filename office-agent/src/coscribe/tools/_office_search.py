"""Grep's search: text files by line, Office files and PDFs by their own unit of navigation."""

from __future__ import annotations

import logging
import os
import re
from collections.abc import Callable, Generator, Iterator, Mapping
from dataclasses import dataclass
from itertools import islice
from pathlib import Path
from typing import Any
from zipfile import BadZipFile, ZipFile

from ._workspace import WorkspaceScope

logger = logging.getLogger(__name__)

_FORMATS = frozenset({".docx", ".xlsx", ".pptx", ".pdf"})
_MAX_FILES = 100
_MAX_HEAD = 500
_MAX_LINE = 400
_OUTPUT_MODES = ("content", "files_with_matches", "count")
_MAX_BYTES = 25 * 1024 * 1024
_MAX_PACKAGE_BYTES = 100 * 1024 * 1024
_MAX_ITEMS = 200_000
_MAX_PDF_PAGES = 2_000
_SKIP_DIRS = frozenset({".git", ".venv", "node_modules", "__pycache__"})
Item = tuple[Mapping[str, str | int], str]
# Stands for a part of the file that could not be read, so its search is known to be partial.
_NOT_READ: Mapping[str, str | int] = {"unread": 1}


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


def _slides(path: Path) -> Generator[Item, None, None]:
    from coscribe_pptx.slide_text import read_slide
    from pptx import Presentation

    for number, slide in enumerate(Presentation(str(path)).slides, 1):
        for passage in read_slide(slide):
            if passage.kind == "unread":
                yield _NOT_READ, ""
            elif passage.kind != "picture":
                where = {"slide": number} | ({"part": "notes"} if passage.kind == "notes" else {})
                for text in passage.cells or passage.text.split("\n"):
                    yield where, text


def _pdf(path: Path) -> Generator[Item, None, None]:
    from .office.pdf import pdf_page_texts

    # One page past the limit, so a longer PDF is known to be searched only in part.
    for number, text in pdf_page_texts(path, end_page=_MAX_PDF_PAGES + 1):
        if number > _MAX_PDF_PAGES:
            # The extra physical page marks an incomplete scan even when it has no text lines.
            yield {"page": number}, ""
            return
        for line in text.splitlines():
            yield {"page": number}, line


def _candidates(base: Path, pattern: str, skip: frozenset[str]) -> Iterator[Path]:
    if base.is_file():
        yield base
        return
    for folder, dirs, names in os.walk(base):
        dirs[:] = sorted(d for d in dirs if d not in skip)
        for name in sorted(names):
            candidate = Path(folder) / name
            if candidate.match(pattern):
                yield candidate


def _snippet(text: str, start: int, end: int) -> str:
    if len(text) <= _MAX_LINE:
        return text
    start = max(0, start - 65)
    end += 115
    return ("…" if start else "") + text[start:end] + ("…" if end < len(text) else "")


def _office_items(path: Path) -> tuple[list[Item], bool] | None:
    """The file's text by its own unit of navigation and whether a limit cut it short, or None
    when it is too big to read."""
    suffix = path.suffix.lower()
    if suffix != ".pdf":
        with ZipFile(path) as archive:
            if sum(item.file_size for item in archive.infolist()) > _MAX_PACKAGE_BYTES:
                return None
    readers = {".docx": _word, ".xlsx": _excel, ".pptx": _slides, ".pdf": _pdf}
    items = readers[suffix](path)
    try:
        found = list(islice(items, _MAX_ITEMS + 1))
    finally:
        items.close()
    beyond = {"page": _MAX_PDF_PAGES + 1}
    if suffix == ".pdf" and found and found[-1][0] == beyond:
        return [item for item in found if item[0] != beyond], True
    read = [item for item in found[:_MAX_ITEMS] if item[0] is not _NOT_READ]
    return read, len(read) < len(found)


def _text_items(path: Path, text_of: Callable[[bytes], str | None]) -> tuple[list[Item], bool]:
    text = text_of(path.read_bytes())
    lines = [] if text is None else text.split("\n")
    return [({"line": n}, line) for n, line in enumerate(lines, 1)], False


_UNREADABLE: tuple[type[BaseException], ...] = (
    OSError, ValueError, KeyError, TypeError, RuntimeError, BadZipFile,
)  # fmt: skip


def _unreadable() -> tuple[type[BaseException], ...]:
    from docx.opc.exceptions import PackageNotFoundError as WordPackageNotFound
    from lxml.etree import LxmlError
    from openpyxl.utils.exceptions import InvalidFileException
    from pptx.exc import PackageNotFoundError as PresentationPackageNotFound
    from pypdfium2 import PdfiumError

    return (
        *_UNREADABLE, LxmlError, WordPackageNotFound, InvalidFileException,
        PresentationPackageNotFound, PdfiumError,
    )  # fmt: skip


def _shown(scope: WorkspaceScope, item: Path) -> str:
    """Relative to the workspace, or absolute: a path relative to an extra folder could not be
    passed back to Read."""
    return item.relative_to(scope.root).as_posix() if item.is_relative_to(scope.root) else str(item)


@dataclass(frozen=True)
class GrepRequest:
    query: str
    path: str = "."
    pattern: str = "*"
    regex: bool = False
    ignore_case: bool = False
    output_mode: str = "content"
    context: int = 0
    head_limit: int = 100
    offset: int = 0


def _needle(request: GrepRequest) -> re.Pattern[str]:
    if not request.query:
        raise ValueError("query is empty: give the text to find.")
    flags = re.IGNORECASE if request.ignore_case else 0
    try:
        return re.compile(request.query if request.regex else re.escape(request.query), flags)
    except re.error as exc:
        raise ValueError(f"Invalid regex {request.query!r}: {exc}") from exc


def _entries(
    request: GrepRequest, where: str, items: list[Item], needle: re.Pattern[str]
) -> list[Any]:
    hits = [
        (index, found) for index, (_, text) in enumerate(items) if (found := needle.search(text))
    ]
    if not hits:
        return []
    if request.output_mode == "files_with_matches":
        return [where]
    if request.output_mode == "count":
        return [{"path": where, "count": len(hits)}]
    entries = []
    for index, found in hits:
        location, text = items[index]
        entry: dict[str, Any] = {"path": where, **location, "text": _snippet(text, *found.span())}
        if request.context:
            around = request.context
            entry["before"] = [_snippet(t, 0, 0) for _, t in items[max(0, index - around) : index]]
            entry["after"] = [_snippet(t, 0, 0) for _, t in items[index + 1 : index + 1 + around]]
        entries.append(entry)
    return entries


def grep(
    scope: WorkspaceScope,
    request: GrepRequest,
    text_of: Callable[[bytes], str | None],
    skip: frozenset[str],
) -> dict[str, Any]:
    """Search text files line by line and Word, Excel, PowerPoint and PDF files by paragraph,
    cell, slide or page, without converting or writing any of them."""
    if request.output_mode not in _OUTPUT_MODES:
        raise ValueError(f"output_mode is one of {', '.join(_OUTPUT_MODES)}.")
    needle, unreadable = _needle(request), _unreadable()
    base = scope.resolve(request.path)
    if not base.exists():
        raise ValueError(f"No file or folder at {request.path!r}.")
    offset, limit = max(0, request.offset), max(1, min(request.head_limit, _MAX_HEAD))
    found: list[Any] = []
    skipped: list[str] = []
    partly: list[str] = []
    office_files, truncated, stopped_at, checked = 0, False, "", set()
    for candidate in _candidates(base, request.pattern, skip | _SKIP_DIRS):
        try:
            item = scope.resolve(str(candidate))
        except (OSError, ValueError):
            continue
        if not item.is_file() or item in checked:
            continue
        checked.add(item)
        where, office = _shown(scope, item), item.suffix.lower() in _FORMATS
        if office and office_files >= _MAX_FILES:
            stopped_at = where
            break
        office_files += office
        try:
            if item.stat().st_size > _MAX_BYTES:
                skipped.append(where)
                continue
            read = _office_items(item) if office else _text_items(item, text_of)
        except unreadable:
            logger.debug("Could not search %s", where, exc_info=True)
            skipped.append(where)
            continue
        if read is None:
            skipped.append(where)
            continue
        if read[1]:
            partly.append(where)
        found.extend(_entries(request, where, read[0], needle))
        if len(found) > offset + limit:
            truncated = True
            break
    key = {"content": "matches", "files_with_matches": "files", "count": "counts"}
    result: dict[str, Any] = {
        key[request.output_mode]: found[offset : offset + limit],
        "truncated": truncated or len(found) > offset + limit,
    }
    result["files_searched"] = len(checked) - bool(stopped_at)
    if stopped_at:
        result["not_searched"] = (
            f"{stopped_at} and the files after it: a call reads at most {_MAX_FILES} Word, "
            "Excel, PowerPoint or PDF files. Narrow path or pattern to search them."
        )
    lists = {"skipped": skipped, "partly_searched": partly}
    return result | {name: paths for name, paths in lists.items() if paths}

"""Grep's search: text files by line, Office files and PDFs by their own unit of navigation."""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Callable, Generator, Iterable, Iterator, Mapping
from dataclasses import dataclass
from itertools import islice
from pathlib import Path
from typing import Any
from zipfile import BadZipFile, ZipFile

from .. import private_history
from ._output_truncation import MAX_READ_CHARS
from ._workspace import HeldByRule, WorkspaceScope

logger = logging.getLogger(__name__)

_FORMATS = frozenset({".docx", ".xlsx", ".pptx", ".pdf"})
_MAX_FILES = 100
_MAX_HEAD = 500
_MAX_QUERIES = 20
_MAX_LINE = 400
_OUTPUT_MODES = {"content": "matches", "files_with_matches": "files", "count": "counts"}
_MAX_BYTES = 25 * 1024 * 1024
_MAX_PACKAGE_BYTES = 100 * 1024 * 1024
_MAX_ITEMS = 200_000
_MAX_PDF_PAGES = 2_000
_SKIP_DIRS = frozenset({".git", ".venv", "node_modules", "__pycache__"})
Item = tuple[Mapping[str, str | int], str]
# Stands for a part of the file that was not searched, so its search is known to be partial.
_BEYOND: Mapping[str, str | int] = {"beyond": 1}


def _word(path: Path) -> Generator[Item, None, None]:
    from coscribe_docx import LIST_MARKERS, open_document

    document = open_document(path.read_bytes())
    for text in document.texts():
        yield text.place, text.text
    if set(document.unread()) - {LIST_MARKERS}:
        yield _BEYOND, ""


def _excel(path: Path) -> Generator[Item, None, None]:
    from coscribe_xlsx import open_workbook, value_text
    from openpyxl.utils import get_column_letter

    book = open_workbook(path, read_only=True, data_only=True, keep_links=False)
    try:
        for sheet in book.worksheets:
            for row, cells in enumerate(sheet.iter_rows(values_only=True), 1):
                for column, value in enumerate(cells, 1):
                    location = {"sheet": sheet.title, "cell": f"{get_column_letter(column)}{row}"}
                    yield location, value_text(value)
    finally:
        book.close()


def _slides(path: Path) -> Generator[Item, None, None]:
    from coscribe_pptx.slide_text import read_slide
    from pptx import Presentation

    for number, slide in enumerate(Presentation(str(path)).slides, 1):
        for passage in read_slide(slide):
            if passage.kind == "unread":
                yield _BEYOND, ""
            elif passage.kind != "picture":
                where = {"slide": number} | ({"part": "notes"} if passage.kind == "notes" else {})
                for text in passage.cells or passage.text.split("\n"):
                    yield where, text


def _pdf(path: Path) -> Generator[Item, None, None]:
    from .office.pdf import pdf_page_texts

    # One page past the limit, so a longer PDF is known to be searched only in part.
    for number, text in pdf_page_texts(path, end_page=_MAX_PDF_PAGES + 1):
        if number > _MAX_PDF_PAGES:
            yield _BEYOND, ""
            return
        for line in text.splitlines():
            yield {"page": number}, line


def _candidates(base: Path, pattern: str, skip: frozenset[str]) -> Iterator[Path]:
    if base.is_file():
        yield base
        return
    for folder, dirs, names in private_history.walk(base):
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
    read = [item for item in found[:_MAX_ITEMS] if item[0] is not _BEYOND]
    return read, len(read) < len(found)


def _text_items(path: Path, text_of: Callable[[bytes], str | None]) -> tuple[list[Item], bool]:
    text = text_of(path.read_bytes())
    lines = [] if text is None else text.split("\n")
    return [({"line": n}, line) for n, line in enumerate(lines, 1)], False


_UNREADABLE: tuple[type[BaseException], ...] = (
    OSError, ValueError, KeyError, TypeError, RuntimeError, BadZipFile,
)  # fmt: skip


def _unreadable() -> tuple[type[BaseException], ...]:
    from lxml.etree import LxmlError
    from openpyxl.utils.exceptions import InvalidFileException
    from pptx.exc import PackageNotFoundError as PresentationPackageNotFound
    from pypdfium2 import PdfiumError

    return (
        *_UNREADABLE, LxmlError, InvalidFileException, PresentationPackageNotFound,
        PdfiumError,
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
    additional_queries: tuple[str, ...] = ()


def _needle(request: GrepRequest, query: str) -> re.Pattern[str]:
    if not isinstance(query, str):
        raise ValueError("Each query must be a string.")
    if not query:
        raise ValueError("query is empty: give the text to find.")
    flags = re.IGNORECASE if request.ignore_case else 0
    try:
        return re.compile(query if request.regex else re.escape(query), flags)
    except re.error as exc:
        raise ValueError(f"Invalid regex {query!r}: {exc}") from exc


def _entries(
    request: GrepRequest, where: str, items: list[Item], needle: re.Pattern[str]
) -> Iterator[Any]:
    hits = (
        (index, found) for index, (_, text) in enumerate(items) if (found := needle.search(text))
    )
    if request.output_mode == "files_with_matches":
        if next(hits, None) is not None:
            yield where
        return
    if request.output_mode == "count":
        if count := sum(1 for _ in hits):
            yield {"path": where, "count": count}
        return
    for index, found in hits:
        location, text = items[index]
        entry: dict[str, Any] = {"path": where, **location, "text": _snippet(text, *found.span())}
        if request.context:
            around = request.context
            entry["before"] = [_snippet(t, 0, 0) for _, t in items[max(0, index - around) : index]]
            entry["after"] = [_snippet(t, 0, 0) for _, t in items[index + 1 : index + 1 + around]]
        yield entry


def _read_file(
    item: Path, text_of: Callable[[bytes], str | None]
) -> tuple[list[Item], bool] | None:
    try:
        if item.stat().st_size > _MAX_BYTES:
            return None
        if item.suffix.lower() in _FORMATS:
            return _office_items(item)
        return _text_items(item, text_of)
    except _unreadable():
        logger.debug("Could not search %s", item, exc_info=True)
        return None


def _term_pages(
    request: GrepRequest,
    terms: list[tuple[str, re.Pattern[str]]],
    where: str,
    read: tuple[list[Item], bool] | None,
) -> dict[str, Any]:
    key = _OUTPUT_MODES[request.output_mode]
    items, partial = read if read is not None else ([], False)
    info: dict[str, Any] = {"files_searched": 1}
    if read is None:
        info["skipped"] = [where]
    elif partial:
        info["partly_searched"] = [where]
    results = [{"query": q, key: [], "truncated": False, **info} for q, _ in terms]
    response = {"results": results, "truncated": False}
    space = MAX_READ_CHARS - len(json.dumps(response, ensure_ascii=False))
    if space < 0:
        raise ValueError("The query list is too long. Search fewer or shorter terms.")
    offset = min(max(0, request.offset), len(items))
    limit = max(1, min(request.head_limit, _MAX_HEAD))
    pending = [
        (result, islice(_entries(request, where, items, needle), offset, None))
        for (_, needle), result in zip(terms, results, strict=True)
    ]
    # A common first term must not use up every place before a rarer one gets a turn.
    remaining = _MAX_HEAD
    while pending:
        more = []
        for result, entries in pending:
            entry = next(entries, None)
            if entry is None:
                continue
            size = len(json.dumps(entry, ensure_ascii=False)) + 2
            if not remaining or size > space or len(result[key]) >= limit:
                result["truncated"] = response["truncated"] = True
                continue
            result[key].append(entry)
            space -= size
            remaining -= 1
            more.append((result, entries))
        pending = more
    return response


def _readable(scope: WorkspaceScope, found: Iterable[Path], held: list[Path]) -> Iterator[Path]:
    """The files among `found` a search may open; `held` takes those a rule keeps from it."""
    for candidate in found:
        try:
            item = scope.resolve(str(candidate))
        except HeldByRule:
            held.append(candidate)
        except (OSError, ValueError):
            continue
        else:
            if item.is_file():
                yield item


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
    if not isinstance(request.additional_queries, (list, tuple)):
        raise ValueError("additional_queries must be an array of strings.")
    if request.additional_queries:
        if len(request.additional_queries) >= _MAX_QUERIES:
            raise ValueError(f"Give at most {_MAX_QUERIES} terms including query.")
        queries = (request.query, *request.additional_queries)
        terms = [(query, _needle(request, query)) for query in queries]
        path = scope.resolve(request.path)
        if not path.is_file() or path.suffix.lower() not in (".docx", ".pdf"):
            raise ValueError("For additional_queries, give the path to one .docx or .pdf file.")
        return _term_pages(request, terms, _shown(scope, path), _read_file(path, text_of))
    needle = _needle(request, request.query)
    base = scope.resolve(request.path)
    if not base.exists():
        raise ValueError(f"No file or folder at {request.path!r}.")
    offset, limit = max(0, request.offset), max(1, min(request.head_limit, _MAX_HEAD))
    found: list[Any] = []
    skipped: list[str] = []
    partly: list[str] = []
    office_files, truncated, stopped_at, checked = 0, False, "", set()
    held: list[Path] = []
    for item in _readable(scope, _candidates(base, request.pattern, skip | _SKIP_DIRS), held):
        if item in checked:
            continue
        checked.add(item)
        where, office = _shown(scope, item), item.suffix.lower() in _FORMATS
        if office and office_files >= _MAX_FILES:
            stopped_at = where
            break
        office_files += office
        read = _read_file(item, text_of)
        if read is None:
            skipped.append(where)
            continue
        if read[1]:
            partly.append(where)
        found.extend(_entries(request, where, read[0], needle))
        if len(found) > offset + limit:
            truncated = True
            break
    result: dict[str, Any] = {
        _OUTPUT_MODES[request.output_mode]: found[offset : offset + limit],
        "truncated": truncated or len(found) > offset + limit,
    }
    result["files_searched"] = len(checked) - bool(stopped_at)
    if held:
        result["held_by_rule"] = f"The workspace's settings keep {len(held)} here from being read."
    if stopped_at:
        result["not_searched"] = (
            f"{stopped_at} and the files after it: a call reads at most {_MAX_FILES} Word, "
            "Excel, PowerPoint or PDF files. Narrow path or pattern to search them."
        )
    lists = {"skipped": skipped, "partly_searched": partly}
    return result | {name: paths for name, paths in lists.items() if paths}

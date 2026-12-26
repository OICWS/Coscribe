"""Read-only Word previews produced by the same local engines as file conversion."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import shutil
import tempfile
import zlib
from collections import OrderedDict
from collections.abc import AsyncIterator, Awaitable, Callable
from enum import Enum
from pathlib import Path
from threading import Lock
from xml.etree.ElementTree import Element, ParseError, iterparse
from zipfile import BadZipFile, ZipFile

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse
from lxml.etree import XMLSyntaxError
from watchfiles import awatch

from ..tools import WorkspaceScope, build_convert_tools
from ..tools.office.docx import REVISION_KINDS, changes_outside_the_body
from .preview_revision import preview_version as word_preview_version

_MAX_DOCX_BYTES = 50 * 1024 * 1024
_MAX_PDF_BYTES = 32 * 1024 * 1024
_MAX_CACHE_BYTES = 48 * 1024 * 1024
_WORD_DOCUMENT_TYPE = (
    b"application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"
)
# The kinds come from CheckDocument's definition; the Strict namespace is added here.
_REVISION_TAGS = {
    f"{{{namespace}}}{kind}"
    for namespace in (
        "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
        "http://purl.oclc.org/ooxml/wordprocessingml/main",
    )
    for kind in REVISION_KINDS
}
logger = logging.getLogger(__name__)


class _PreviewProblem(Enum):
    TOO_LARGE = "This document is too large to preview. Open it in its own app."
    INVALID = "This file is not a standard Word DOCX document."
    MACROS = "Word preview is unavailable for documents containing macros."
    DAMAGED = "This Word document is damaged or password-protected."
    CHANGED = "The document changed while the preview was starting. Try again."
    OUTPUT_TOO_LARGE = "The generated preview is too large to display. Open it in its own app."
    CONVERSION_FAILED = (
        "Couldn't prepare a Word preview. Check that Word, WPS, or LibreOffice is available, "
        "or open the original."
    )


class _WordPreviewError(ValueError):
    def __init__(self, problem: _PreviewProblem) -> None:
        super().__init__(problem.value)
        self.problem = problem


def _body_has_revisions(archive: ZipFile) -> bool:
    parents: list[Element] = []
    tracked_changes = False
    with archive.open("word/document.xml") as document:
        for event, element in iterparse(document, events=("start", "end")):
            if event == "start":
                parents.append(element)
            else:
                tracked_changes |= element.tag in _REVISION_TAGS
                parents.pop()
                # Keep memory bounded even for a long document story.
                if parents:
                    parents[-1].remove(element)
    return tracked_changes


def _check_document(path: Path) -> bool:
    # An Office file renamed to DOCX must not reach the preview engine as a macro-enabled file.
    try:
        with ZipFile(path) as archive:
            types = archive.getinfo("[Content_Types].xml")
            with archive.open(types) as content:
                manifest = content.read(512 * 1024).replace(b"\0", b"")
            if _WORD_DOCUMENT_TYPE not in manifest or b"macroEnabled" in manifest:
                raise _WordPreviewError(_PreviewProblem.INVALID)
            if any(part.filename.lower().endswith("vbaproject.bin") for part in archive.infolist()):
                raise _WordPreviewError(_PreviewProblem.MACROS)

            # The body is streamed; headers, footers and notes are small and counted by the
            # same function CheckDocument uses.
            return _body_has_revisions(archive) or bool(changes_outside_the_body(path))
    except _WordPreviewError:
        raise
    except (
        BadZipFile,
        EOFError,
        LookupError,
        ParseError,
        RuntimeError,
        ValueError,
        XMLSyntaxError,
        zlib.error,
    ):
        raise _WordPreviewError(_PreviewProblem.DAMAGED) from None


class WordPreviews:
    def __init__(self, state_dir: Path) -> None:
        self._state_dir = state_dir
        self._cache: OrderedDict[tuple[Path, str], tuple[bytes, bool, str]] = OrderedDict()
        self._lock = Lock()

    def get(
        self, scope: WorkspaceScope, path: str, source: Path, version: str
    ) -> tuple[bytes, bool, str]:
        key = (source, version)
        # The Office worker and its app instance are shared. Concurrent clicks on the same
        # document should share the results, even if an earlier HTTP request disconnected.
        with self._lock:
            _check_current(scope, path, source, version)
            if key in self._cache:
                self._cache.move_to_end(key)
                return self._cache[key]
            data = self._convert(source, version)
            _check_current(scope, path, source, version)
            self._cache[key] = data
            while (
                len(self._cache) > 6
                or sum(len(pdf) for pdf, _, _ in self._cache.values()) > _MAX_CACHE_BYTES
            ):
                self._cache.popitem(last=False)
            return data

    def _convert(self, source: Path, version: str) -> tuple[bytes, bool, str]:
        # Word can return an existing open Document object when asked to open its path again.
        # Using a separate path means the converter can only close the copy it opened.
        with tempfile.TemporaryDirectory(prefix="coscribe_word_preview_") as directory:
            folder = Path(directory)
            snapshot = folder / "document.docx"
            shutil.copyfile(source, snapshot)
            if word_preview_version(source) != version:
                raise _WordPreviewError(_PreviewProblem.CHANGED)
            tracked_changes = _check_document(snapshot)
            with snapshot.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
            target = folder / "preview.pdf"
            convert = build_convert_tools(folder, state_dir=self._state_dir)[0]
            try:
                convert("document.docx", "pdf", "preview.pdf")
                size = target.stat().st_size
            except (OSError, ValueError) as exc:
                raise _WordPreviewError(_PreviewProblem.CONVERSION_FAILED) from exc
            if size > _MAX_PDF_BYTES:
                raise _WordPreviewError(_PreviewProblem.OUTPUT_TOO_LARGE)
            return target.read_bytes(), tracked_changes, digest


def _source(scope: WorkspaceScope, path: str) -> Path:
    file = scope.viewer_source(path)
    if file.suffix.lower() != ".docx" or not file.is_file():
        raise FileNotFoundError
    return file


async def _word_versions(
    source: Path, current: Callable[[], Awaitable[Path]]
) -> AsyncIterator[str]:
    # Office commonly saves by replacing the source. Watch its directory, not its old inode.
    previous: str | None = ""
    try:
        async for _ in awatch(
            source.parent,
            recursive=False,
            debounce=180,
            step=55,
            rust_timeout=2000,
            yield_on_timeout=True,
            watch_filter=lambda _, name: Path(name) == source,
        ):
            try:
                version = await asyncio.to_thread(word_preview_version, await current())
            except (OSError, ValueError):
                version = None
            if version != previous:
                previous = version
                yield f"data: {json.dumps(version)}\n\n"
            else:
                yield ": heartbeat\n\n"
    except OSError:
        # The directory may itself have been removed. EventSource can reconnect.
        return


def _check_current(scope: WorkspaceScope, path: str, source: Path, version: str) -> None:
    if _source(scope, path) != source or word_preview_version(source) != version:
        raise _WordPreviewError(_PreviewProblem.CHANGED)


def add_word_preview_routes(
    router: APIRouter, _scope: Callable[[str], Awaitable[WorkspaceScope]], state_dir: Path
) -> None:
    word_previews = WordPreviews(state_dir)

    async def word_versions(path: str, thread_id: str) -> Response:
        async def current() -> Path:
            return _source(await _scope(thread_id), path)

        try:
            source = (await _scope(thread_id)).viewer_source(path)
            if source.suffix.lower() != ".docx" or not source.parent.is_dir():
                return Response(status_code=404)
        except PermissionError:
            return Response(status_code=403)
        except (OSError, ValueError):
            return Response(status_code=404)
        return StreamingResponse(
            _word_versions(source, current),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-store"},
        )

    router.add_api_route(
        "/api/attachment/docx/versions",
        word_versions,
        methods=["GET"],
        response_class=StreamingResponse,
    )

    @router.post("/api/attachment/docx", response_class=Response)
    async def get_word_preview(request: Request, path: str, thread_id: str) -> Response:
        try:
            scope = await _scope(thread_id)
            file_path = _source(scope, path)
            if file_path.stat().st_size > _MAX_DOCX_BYTES:
                raise _WordPreviewError(_PreviewProblem.TOO_LARGE)
            version = word_preview_version(file_path)
            headers = {"ETag": version, "Cache-Control": "no-store"}
            if request.method == "HEAD":
                return Response(headers=headers)
            pdf, tracked_changes, digest = await asyncio.to_thread(
                word_previews.get, scope, path, file_path, version
            )
            _check_current(await _scope(thread_id), path, file_path, version)
            headers["X-Coscribe-File-Revision"] = digest
            headers["X-Coscribe-Has-Tracked-Changes"] = "true" if tracked_changes else "false"
            return Response(pdf, media_type="application/pdf", headers=headers)
        except PermissionError:
            return JSONResponse(
                {"error": "This document cannot be opened from this conversation."}, status_code=403
            )
        except FileNotFoundError:
            return JSONResponse({"error": "No such Word document."}, status_code=404)
        except _WordPreviewError as exc:
            if exc.problem is _PreviewProblem.CHANGED:
                return JSONResponse({"error": exc.problem.value}, status_code=409)
            if exc.problem is _PreviewProblem.CONVERSION_FAILED:
                logger.warning("Word preview conversion failed", exc_info=True)
            return JSONResponse({"error": exc.problem.value}, status_code=422)
        except (OSError, ValueError):
            logger.warning("Word preview could not read the document", exc_info=True)
            return JSONResponse(
                {"error": "Couldn't read the Word document for preview."}, status_code=422
            )

    # HEAD exposes the source version only. Preview generation uses the launch-token-guarded POST.
    router.add_api_route(
        "/api/attachment/docx", get_word_preview, methods=["HEAD"], include_in_schema=False
    )

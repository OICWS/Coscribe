"""Files routes."""

from __future__ import annotations

import asyncio
import re
from collections.abc import Callable
from datetime import datetime
from functools import partial
from pathlib import Path
from typing import Annotated, Any, TypeVar

from fastapi import (
    APIRouter,
    Form,
    HTTPException,
    UploadFile,
)
from fastapi.responses import FileResponse, JSONResponse, Response

from ... import private_history, tools
from ...conversation import ChatFiles, viewer_file
from ...runtime import Environments
from ...tools import (
    PresentationToolkit,
    SpreadsheetToolkit,
    WorkspaceScope,
    pdf_page_count,
    render_pdf_page,
)
from ...tools.web import SCREENSHOT_FOLDER
from ..preview_revision import read_preview
from ..state import AppState
from ..word_preview import add_word_preview_routes
from .shared import MAX_UPLOAD_BYTES

_PREVIEW_NAME_RE = re.compile(r"[0-9a-f]{32}\.png")  # tools/_thumbnail.py's uuid4().hex naming


_KINDS = {
    "images": frozenset(".png .jpg .jpeg .gif .webp .bmp .svg .tif .tiff .heic .ico".split()),
    "documents": frozenset(
        ".pdf .doc .docx .odt .rtf .txt .md .ppt .pptx .odp .key .pages .htm .html .epub .eml "
        ".msg".split()
    ),
    "data": frozenset(
        ".xls .xlsx .xlsm .ods .csv .tsv .json .jsonl .xml .yaml .yml .parquet .sqlite .db".split()
    ),
}


def _upload_folder(filename: str, *, pasted: bool) -> str:
    """Where in `.coscribe/uploads/` a file goes (decision 0044): by its extension, so the same
    file always lands in the same place, never by what a model makes of it."""
    if pasted:
        return "screenshots"
    suffix = Path(filename).suffix.lower()
    return next((kind for kind, suffixes in _KINDS.items() if suffix in suffixes), "other")


def _upload_name(filename: str, *, pasted: bool) -> str:
    if pasted:
        suffix = Path(filename).suffix.lower() or ".png"
        return f"screenshot-{datetime.now().strftime('%Y-%m-%d-%H%M%S')}{suffix}"
    name = Path(filename).name
    return name if name not in {"", ".", ".."} else "upload"


def _save_upload(root: Path, filename: str, content: bytes, *, pasted: bool) -> Path:
    folder = root / ".coscribe" / "uploads" / _upload_folder(filename, pasted=pasted)
    private_history.check(folder)
    folder.mkdir(parents=True, exist_ok=True)
    # A name never changes once the model has the path, so a second file with it gets a new one.
    return tools.document_files.publish_new(
        folder / _upload_name(filename, pasted=pasted), lambda draft: draft.write_bytes(content)
    )


def _png_in(folder: Path, name: str) -> Response:
    path = folder / name
    if not _PREVIEW_NAME_RE.fullmatch(name) or private_history.hidden(path) or not path.is_file():
        return JSONResponse({"error": "not found"}, status_code=404)
    return FileResponse(path, media_type="image/png")


_Result = TypeVar("_Result")


async def _viewer_read(
    scope: WorkspaceScope, path: str, source: Path, read: Callable[[], _Result]
) -> _Result:
    def check() -> None:
        if scope.viewer_source(path) != source:
            raise PermissionError

    def worker() -> _Result:
        check()
        return read()

    result = await asyncio.to_thread(worker)
    check()
    return result


async def _spreadsheet_response(
    scope: WorkspaceScope, path: str, sheet: str | None
) -> JSONResponse:
    """Read one worksheet without evaluating formulas or updating the workbook."""
    from zipfile import BadZipFile

    from openpyxl.utils.exceptions import InvalidFileException

    from ..spreadsheet_preview import WorkbookTooLarge, read_spreadsheet

    try:
        found = scope.viewer_source(path)
        if found.suffix.lower() != ".xlsx" or not found.is_file():
            return JSONResponse({"error": "This workbook could not be found."}, status_code=404)

        def check_source() -> None:
            if scope.viewer_source(path) != found:
                raise PermissionError

        preview = await asyncio.to_thread(
            read_preview, read_spreadsheet, found, sheet, check_source=check_source
        )
        check_source()
    except PermissionError:
        return JSONResponse({"error": "This workbook cannot be accessed."}, status_code=403)
    except WorkbookTooLarge:
        return JSONResponse(
            {"error": "This workbook is too large to preview here."}, status_code=413
        )
    except (
        BadZipFile,
        InvalidFileException,
        KeyError,
        IndexError,
        TypeError,
        ValueError,
        OSError,
        SyntaxError,
    ):
        return JSONResponse({"error": "This workbook could not be opened."}, status_code=422)
    return JSONResponse(preview, headers={"Cache-Control": "no-store"})


async def _file_scope(
    state: AppState, thread_id: str, *, include_grants: bool = False
) -> WorkspaceScope:
    if not thread_id:
        return WorkspaceScope(state.settings.workspace_root)
    session = await state.get_session(thread_id)
    current = session.workspace_scope()
    if include_grants:
        grants = Environments(state.settings.state_dir).thread_folders(thread_id)
        current = WorkspaceScope(
            current.root,
            extra_readable=[*current.extra_readable, *grants],
            extra_writable=[
                *current.extra_writable,
                *(p for p, access in grants.items() if access != "read"),
            ],
        )
    scope = state.thread_files.review_scope(thread_id, current)
    if scope is None:
        raise HTTPException(403, "This run's workspace is unavailable.")
    if include_grants and scope is not current:
        # Run review filters the original folders against today's task. Restore
        # write access only where both the live session and that filter agree.
        return WorkspaceScope(
            scope.root,
            extra_readable=scope.extra_readable,
            extra_writable=[p for p in current.extra_writable if p in scope.extra_readable],
        )
    if not include_grants:
        # Only the viewer follows the live selection. A running turn keeps
        # its own workspace until the user applies a change.
        def live() -> WorkspaceScope | None:
            if state.sessions.get(thread_id) is not session:
                return None
            return state.thread_files.review_scope(thread_id, session.workspace_scope())

        scope.viewer_scope = live
    return scope


def _cell_routes(router: APIRouter, state: AppState) -> None:
    async def cells(thread_id: str, path: str, apply: tuple[str, str] | None) -> JSONResponse:
        drafts = SpreadsheetToolkit.drafts(state.settings.state_dir, thread_id)
        try:
            result = await asyncio.to_thread(
                drafts.recover,
                await _file_scope(state, thread_id, include_grants=True),
                path,
                apply=apply,
            )
        except (FileNotFoundError, PermissionError):
            return JSONResponse({"error": "No cell draft for this workbook."}, status_code=404)
        except drafts.Changed:
            return JSONResponse(
                {"error": "Read the current workbook and draft again."}, status_code=409
            )
        except Exception:
            return JSONResponse({"error": "Could not recover this cell edit."}, status_code=422)
        return JSONResponse(result, headers={"Cache-Control": "no-store"})

    async def review_cells(thread_id: str, path: str) -> JSONResponse:
        return await cells(thread_id, path, None)

    async def apply_cells(thread_id: str, draft_id: str, path: str, version: str) -> JSONResponse:
        return await cells(thread_id, path, (draft_id, version))

    base = "/api/threads/{thread_id}/cell-drafts"
    router.add_api_route(base + "/review", review_cells, methods=["POST"])
    router.add_api_route(base + "/{draft_id}/apply", apply_cells, methods=["POST"])


def _attachment_pdf(scope: WorkspaceScope, path: str) -> tuple[WorkspaceScope, Path] | JSONResponse:
    try:
        file_path = scope.viewer_source(path)
    except PermissionError:
        return JSONResponse({"error": "Path is outside the workspace."}, status_code=400)
    if file_path.suffix.lower() != ".pdf" or not file_path.is_file():
        return JSONResponse({"error": "No such PDF."}, status_code=404)
    return scope, file_path


def _viewer_route(router: APIRouter, state: AppState) -> None:
    async def get_open_file(thread_id: str, path: str) -> JSONResponse:
        scope = await _file_scope(state, thread_id)
        try:
            source = scope.viewer_source(path)
            opened = await _viewer_read(
                scope, path, source, lambda: viewer_file(scope, str(source))
            )
        except (OSError, ValueError, RuntimeError):
            opened = None
        if opened is None:
            return JSONResponse({"error": "Could not verify the open file."}, status_code=404)
        return JSONResponse(opened, headers={"Cache-Control": "no-store"})

    router.add_api_route("/api/threads/{thread_id}/open-file", get_open_file, methods=["GET"])


def router(state: AppState) -> APIRouter:
    router = APIRouter()
    settings = state.settings
    _scope = partial(_file_scope, state)

    add_word_preview_routes(router, _scope, settings.state_dir)
    _cell_routes(router, state)
    _viewer_route(router, state)

    @router.post("/api/upload")
    async def upload_file(
        file: UploadFile,
        thread_id: Annotated[str, Form()] = "",
        pasted: Annotated[bool, Form()] = False,
    ) -> JSONResponse:
        """An attached file, or a pasted picture, saved in the conversation's folder under
        `.coscribe/uploads/<kind>/` (decision 0044); the path returned is relative to that
        folder, as the model reads it."""
        content = await file.read()
        if len(content) > MAX_UPLOAD_BYTES:
            return JSONResponse({"error": "file too large (max 25MB)"}, status_code=413)
        scope = await _scope(thread_id)
        try:
            path = _save_upload(scope.root, file.filename or "upload", content, pasted=pasted)
        except OSError:
            return JSONResponse(
                {"error": f"Couldn't save it in {scope.root}: the folder can't be written."},
                status_code=409,
            )
        if thread_id and (record := ChatFiles.record(settings.state_dir, thread_id)):
            record.uploaded(path)
        return JSONResponse({"path": scope.relative(path), "bytes_written": len(content)})

    @router.get("/api/attachment/pdf")
    async def get_attachment_pdf_info(path: str, thread_id: str = "") -> JSONResponse:
        """How many pages an attached PDF has, for the preview dialog."""
        found = _attachment_pdf(await _scope(thread_id), path)
        if isinstance(found, JSONResponse):
            return found
        try:
            scope, source = found
            pages = await _viewer_read(scope, path, source, lambda: pdf_page_count(source))
            return JSONResponse({"pages": pages})
        except Exception:  # noqa: BLE001 -- a PDF PDFium can't open is shown as such
            return JSONResponse({"error": "This PDF can't be opened."}, status_code=422)

    async def spreadsheet(path: str, thread_id: str = "", sheet: str | None = None) -> JSONResponse:
        return await _spreadsheet_response(await _scope(thread_id), path, sheet)

    router.add_api_route("/api/attachment/xlsx", spreadsheet, methods=["POST"])

    @router.get("/api/attachment/pdf/page")
    async def get_attachment_pdf_page(
        path: str, page: int = 1, width: int = 600, thread_id: str = ""
    ) -> Response:
        found = _attachment_pdf(await _scope(thread_id), path)
        if isinstance(found, JSONResponse):
            return found
        try:
            scope, source = found
            png = await _viewer_read(
                scope, path, source, lambda: render_pdf_page(source, page, width)
            )
        except ValueError as exc:
            return JSONResponse({"error": str(exc)}, status_code=404)
        except Exception:  # noqa: BLE001 -- see above
            return JSONResponse({"error": "This PDF can't be opened."}, status_code=422)
        # The same address shows whatever the file holds now: it may be edited between two looks.
        return Response(png, media_type="image/png", headers={"Cache-Control": "no-store"})

    @router.get("/api/previews/{name}")
    async def get_preview(name: str) -> Response:
        try:
            (png,) = await asyncio.to_thread(
                tools.document_files.preview_bytes,
                settings.state_dir,
                [name],
                state.thread_files.query_scope,
            )
        except OSError:
            return JSONResponse({"error": "Preview unavailable."}, status_code=404)
        return Response(png, media_type="image/png", headers={"Cache-Control": "no-store"})

    @router.get("/api/screenshots/{name}")
    async def get_screenshot(name: str) -> Response:
        # Same shape check as previews: only a page_screenshot file name.
        return _png_in(settings.state_dir / SCREENSHOT_FOLDER, name)

    @router.get("/api/pptx-shapes")
    async def get_pptx_shapes(path: str, slide: int, thread_id: str = "") -> JSONResponse:
        # Backs the click-a-shape-in-the-preview-to-target-it feature
        # (ChatLog.tsx's PptxShapeOverlay): the frontend already has
        # `path` from the tool call's own `arguments.path` and picks
        # `slide` from `arguments.slide` (edits) or defaults to 1 (a
        # fresh WritePresentation), then overlays clickable regions on top of
        # the already-rendered preview image using this endpoint's
        # inch-based bboxes (converted to on-screen percentages -- see
        # PresentationToolkit.list_pptx_shapes's own docstring for why
        # inches, not pixels). Same underlying method the LLM-facing
        # ListShapes tool calls -- this is a plain, ungated REST
        # read, not a tool call, since it's UI-only (never reaches the
        # model, never touches the audit log a real tool call would).
        scope = await _scope(thread_id)
        toolkit = PresentationToolkit(
            scope.root,
            state_dir=settings.state_dir,
            extra_readable=scope.extra_readable,
            extra_writable=scope.extra_writable,
        )
        try:
            source = scope.viewer_source(path)
            result = await _viewer_read(
                scope, path, source, lambda: toolkit.list_pptx_shapes(path=path, slide=slide)
            )
        except Exception as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)
        return JSONResponse(result)

    @router.get("/api/browse-dirs")
    async def browse_dirs(path: str | None = None) -> dict[str, Any]:
        # Direct port of the old hand-rolled runtime's identical endpoint
        # (deleted in the web cutover, see runtime_lg/README.md) -- missing
        # here entirely was a real live-reported bug: app.js (shared by
        # both backends while they coexisted) drives this folder-browser
        # modal for the Settings panel's extra_readable_dirs/
        # extra_writable_dirs picker, but this app didn't define the route
        # yet at the time, so the fetch 404'd and the modal opened empty/
        # broken with no error surfaced. Same deliberately-unrestricted
        # trust model as before: no auth, local-only, and the user could
        # already type any absolute path into that field by hand.
        return _directories(path)

    return router


def _directories(path: str | None) -> dict[str, Any]:
    target = Path(path).expanduser() if path else Path.home()
    try:
        resolved = target.resolve()
    except OSError as exc:
        return {"error": str(exc)}
    if private_history.hidden(resolved):
        return {"error": "Folder unavailable"}
    if not resolved.is_dir():
        return {"error": f"Not a directory: {resolved}"}
    directories = []
    try:
        for entry in resolved.iterdir():
            try:
                if not private_history.hidden(entry) and entry.is_dir():
                    directories.append({"name": entry.name, "path": str(entry)})
            except OSError:
                continue  # unreadable entry (permissions, broken link, ...) -- skip it
    except OSError as exc:
        return {"error": str(exc)}
    return {
        "path": str(resolved),
        "parent": str(resolved.parent) if resolved.parent != resolved else None,
        "directories": sorted(directories, key=lambda d: d["name"].lower()),
    }

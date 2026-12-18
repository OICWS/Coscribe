"""A Design or Dashboard artifact's page (an .html file), served for a frame to show; a dashboard
gets its datasets and chart library put into it, since the frame has no network."""

from __future__ import annotations

import asyncio
import hashlib
from pathlib import Path, PurePosixPath
from typing import Any, Literal

from coscribe_dashboard import DashboardDataError, is_dashboard, read_dashboard_data
from fastapi import APIRouter
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel

from ... import tools
from ...conversation import (
    BoardEditError,
    BoardElementChanged,
    CanvasError,
    NoBrowser,
    NothingToUndo,
    NotSquare,
    PageShotError,
    PageWrittenSince,
    board_edit_file,
    canvas_folder,
    commit_board_edit,
    export_board,
    is_canvas,
    place_on_canvas,
    plan_board_edit,
    read_canvas,
    redo_board_edit,
    served_page,
    steps_left,
    undo_board_edit,
)
from ..state import AppState

_MEDIA = {".html": "text/html; charset=utf-8"}
_MAX_BYTES = 8 * 1024 * 1024
# The page may run its own script and style but has no origin of its own and no way out: no
# network, no frames, no forms, no navigation. That is what lets the app show a page a model wrote.
_POLICY = (
    "sandbox allow-scripts; default-src 'none'; script-src 'unsafe-inline'; "
    "style-src 'unsafe-inline'; img-src data: blob:; font-src data:; media-src data: blob:"
)
_HEADERS = {
    "Content-Security-Policy": _POLICY,
    "X-Content-Type-Options": "nosniff",
    "Cache-Control": "no-store",
}


# Added to the copy served for printing: the page prints when the app asks and says when it is
# done. The page has no other way to be told, because its frame has no origin to message.
_PRINT_HOOK = (
    b"<script>addEventListener('message',function(e){if(e.source!==parent||e.data!=='coscribe-print')"
    b"return;addEventListener('afterprint',function(){parent.postMessage('coscribe-printed','*')},"
    b"{once:true});setTimeout(function(){print()},50)})</script>"
)


def canvas_cover(file: Path) -> Path:
    """A canvas stands for its first artboard where one page is shown (a card, a download)."""
    try:
        boards = read_canvas(file)["boards"]
    except CanvasError:
        return file
    return canvas_folder(file) / boards[0]["file"] if boards else file


def design_response(
    file: Path, *, for_print: bool = False, scheme: str | None = None, revision_only: bool = False
) -> Response:
    """The design file with the policy that keeps it inside its frame."""
    if is_canvas(file):
        file = canvas_cover(file)
    media = _MEDIA.get(file.suffix.lower())
    if media is None or not file.is_file():
        return JSONResponse({"error": "No design at that path"}, status_code=404)
    try:
        if file.stat().st_size > _MAX_BYTES:
            return JSONResponse({"error": "This design is too large to show"}, status_code=413)
        body = served_page(file, file.read_bytes(), scheme)
    except OSError:
        return JSONResponse({"error": "This design could not be read"}, status_code=404)
    if revision_only:
        # Hash the bytes after embedding datasets, board parts, pictures and variables.
        return JSONResponse({"revision": hashlib.sha256(body).hexdigest()}, headers=_HEADERS)
    if for_print:
        body += _PRINT_HOOK
    return Response(body, media_type=media, headers=_HEADERS)


class CanvasPlacement(BaseModel):
    revision: str
    # Board id -> any of x, y, width, height.
    boards: dict[str, dict[str, float]] = {}
    notes: list[dict[str, Any]] | None = None
    # Variable name -> its new value; only variables the canvas declares change.
    variables: dict[str, str] = {}


# Fixed texts, not the exception's: what reaches the panel is chosen here.
_ELEMENT_CHANGED = "The page changed since the element was picked; pick it again"
_EDIT_REFUSED = "The panel cannot write that change into this page"
_NOTHING_TO_UNDO = "There is no edit from the panel to take back or do again on this page"
_WRITTEN_SINCE = "The page was written since the panel's last edit, so it was left as it is"


class ElementEdit(BaseModel):
    revision: str
    # The artboard's page as the canvas serves it, and the element as the inspector names it.
    page: str
    element: str
    tag: str
    style: dict[str, str] = {}
    text: str | None = None
    text_before: str | None = None


class ElementUndo(BaseModel):
    revision: str
    page: str


class BoardExport(BaseModel):
    page: str
    kind: Literal["png", "ico"] = "png"
    scheme: Literal["light", "dark"] | None = None


_EXPORT_MEDIA = {"png": "image/png", "ico": "image/x-icon"}
# Fixed texts: what reaches the panel is chosen here, not the exception's.
_NO_BROWSER = "No Edge or Chrome on this computer to draw the artboard with"
_NOT_EXPORTED = "This artboard could not be exported"
_NOT_SQUARE = "An icon is made from a square artboard"


def _export_route(state: AppState) -> Any:
    async def export_board_file(thread_id: str, body: BoardExport) -> Response:
        """One artboard drawn in the computer's own browser and sent back as a PNG or an .ico.
        A POST, not a GET: it starts a browser, so it carries the launch token."""
        page = await _artboard_page(state, thread_id, body.page)
        if page is None:
            return JSONResponse({"error": "No page at that path"}, status_code=404)
        try:
            data = await asyncio.to_thread(export_board, page, body.kind, body.scheme)
        except NoBrowser:
            return JSONResponse({"error": _NO_BROWSER}, status_code=422)
        except NotSquare:
            return JSONResponse({"error": _NOT_SQUARE}, status_code=422)
        except PageShotError:
            return JSONResponse({"error": _NOT_EXPORTED}, status_code=422)
        return Response(data, media_type=_EXPORT_MEDIA[body.kind])

    return export_board_file


def _element_routes(state: AppState) -> tuple[Any, Any, Any, Any]:
    async def put_element(thread_id: str, body: ElementEdit) -> JSONResponse:
        return await _put_element(state, thread_id, body)

    async def undo_element(thread_id: str, body: ElementUndo) -> JSONResponse:
        return await _step_element(state, thread_id, body, redo=False)

    async def redo_element(thread_id: str, body: ElementUndo) -> JSONResponse:
        return await _step_element(state, thread_id, body, redo=True)

    async def element_steps(thread_id: str, page: str) -> JSONResponse:
        """How many of the panel's edits to the page can be undone and redone now."""
        file = await _artboard_page(state, thread_id, page)
        if file is None:
            return JSONResponse({"error": "No page at that path"}, status_code=404)
        directory = state.settings.state_dir
        try:
            with tools.document_files.reserve_files(file.parent):
                return JSONResponse(steps_left(file, directory, include_revision=True))
        except OSError:
            return JSONResponse({"error": _WRITTEN_SINCE}, status_code=409)

    return put_element, undo_element, redo_element, element_steps


async def _artboard_page(state: AppState, thread_id: str, path: str) -> Path | None:
    try:
        page = (await state.get_session(thread_id)).workspace_scope().resolve(path)
    except (PermissionError, OSError, ValueError):
        return None
    return page if page.is_file() else None


async def _put_element(state: AppState, thread_id: str, body: ElementEdit) -> JSONResponse:
    """One element of an artboard changed in the properties panel, written into its page and
    kept for coscribe's next turn and for undo."""
    page = await _artboard_page(state, thread_id, body.page)
    if page is None:
        return JSONResponse({"error": "No page at that path"}, status_code=404)

    session = await state.get_session(thread_id)

    def commit() -> None:
        written, _ = board_edit_file(page, body.element)
        scope = session.workspace_scope()
        if scope.resolve(str(written), write=True) != written:
            raise BoardElementChanged("The selected file changed")
        with tools.document_files.reserve_files(page.parent, page, written):
            if board_edit_file(page, body.element)[0] != written:
                raise BoardElementChanged("The selected part changed")
            _, before, after, said = plan_board_edit(
                page,
                body.element,
                body.tag,
                style=body.style,
                text=body.text,
                text_before=body.text_before,
                revision=body.revision,
            )
            commit_board_edit(written, before, after, said, state.settings.state_dir)

    try:
        await asyncio.to_thread(commit)
    except (BoardElementChanged, OSError):
        return JSONResponse({"error": _ELEMENT_CHANGED}, status_code=409)
    except BoardEditError:
        return JSONResponse({"error": _EDIT_REFUSED}, status_code=422)
    return JSONResponse({"ok": True})


async def _step_element(
    state: AppState, thread_id: str, body: ElementUndo, *, redo: bool
) -> JSONResponse:
    """The panel's last edit to the page taken back, or the last undo done again, while nothing
    else wrote the page."""
    page = await _artboard_page(state, thread_id, body.page)
    if page is None:
        return JSONResponse({"error": "No page at that path"}, status_code=404)
    step = redo_board_edit if redo else undo_board_edit

    session = await state.get_session(thread_id)

    def commit() -> dict[str, int]:
        with tools.document_files.reserve_files(page.parent):
            session.workspace_scope().resolve(str(page), write=True)
            if (
                steps_left(page, state.settings.state_dir, include_revision=True)["revision"]
                != body.revision
            ):
                raise PageWrittenSince("The history changed")
            return step(page, state.settings.state_dir)

    try:
        left = await asyncio.to_thread(commit)
    except NothingToUndo:
        return JSONResponse({"error": _NOTHING_TO_UNDO, "undo": 0, "redo": 0}, status_code=409)
    except (PageWrittenSince, OSError):
        return JSONResponse({"error": _WRITTEN_SINCE, "undo": 0, "redo": 0}, status_code=409)
    return JSONResponse({"ok": True, **left})


def _with_board_paths(path: str, file: Path, canvas: dict[str, Any]) -> dict[str, Any]:
    """Each board with the workspace path its page is served by, beside the canvas file."""
    folder = PurePosixPath(path.replace("\\", "/")).parent / canvas_folder(file).name
    boards = [{**b, "path": str(folder / b["file"])} for b in canvas["boards"]]
    return {**canvas, "boards": boards}


def router(state: AppState) -> APIRouter:
    router = APIRouter()

    async def get_design(
        thread_id: str,
        path: str,
        print: bool = False,
        revision_only: bool = False,
        scheme: Literal["light", "dark"] | None = None,
    ) -> Response:
        try:
            file = (await state.get_session(thread_id)).workspace_scope().resolve(path)
        except (PermissionError, OSError, ValueError):
            return JSONResponse({"error": "No design at that path"}, status_code=404)
        return await asyncio.to_thread(
            design_response, file, for_print=print, scheme=scheme, revision_only=revision_only
        )

    async def get_dashboard(thread_id: str, path: str) -> JSONResponse:
        """What the panel shows above a dashboard: its datasets, where each came from and when;
        404 for a page that is not a dashboard."""
        try:
            file = (await state.get_session(thread_id)).workspace_scope().resolve(path)
            with file.open("rb") as page:
                marked = is_dashboard(page.read(8192))
        except (PermissionError, OSError, ValueError):
            marked = False
        if not marked:
            return JSONResponse({"error": "No dashboard at that path"}, status_code=404)
        try:
            data = read_dashboard_data(file)
        except DashboardDataError:
            # The page itself is told why (`window.coscribe.error`); the panel only says it failed.
            return JSONResponse({"datasets": [], "error": "The dashboard's data could not be read"})
        datasets = [
            {
                "id": name,
                "title": info.get("title") or name,
                "source": info.get("source"),
                "updated": info.get("updated"),
                "rows": len(info["rows"]),
            }
            for name, info in data["datasets"].items()
        ]
        return JSONResponse({"datasets": datasets, "error": None})

    async def canvas_file(thread_id: str, path: str) -> Path | None:
        try:
            file = (await state.get_session(thread_id)).workspace_scope().resolve(path)
        except (PermissionError, OSError, ValueError):
            return None
        return file if is_canvas(file) and file.is_file() else None

    async def get_canvas(thread_id: str, path: str) -> JSONResponse:
        """A Design canvas: its boards (each with the path its page is served by) and notes."""
        file = await canvas_file(thread_id, path)
        if file is None:
            return JSONResponse({"error": "No canvas at that path"}, status_code=404)
        try:
            canvas = read_canvas(file)
        except CanvasError:
            # The panel says only that it failed; coscribe reads the file itself to find why.
            return JSONResponse({"error": "The canvas file could not be read"}, status_code=422)
        return JSONResponse(_with_board_paths(path, file, canvas))

    async def put_canvas(thread_id: str, path: str, body: CanvasPlacement) -> JSONResponse:
        """What the person did on the canvas: boards moved or resized, variables set, notes
        changed."""
        file = await canvas_file(thread_id, path)
        if file is None:
            return JSONResponse({"error": "No canvas at that path"}, status_code=404)
        scope = (await state.get_session(thread_id)).workspace_scope()
        return await asyncio.to_thread(_save_canvas, file, path, body, scope)

    router.add_api_route("/api/threads/{thread_id}/design", get_design, methods=["GET"])
    put_element, undo_element, redo_element, element_steps = _element_routes(state)
    element = "/api/threads/{thread_id}/canvas/element"
    router.add_api_route(element, put_element, methods=["PUT"])
    router.add_api_route(f"{element}/undo", undo_element, methods=["POST"])
    router.add_api_route(f"{element}/redo", redo_element, methods=["POST"])
    router.add_api_route(f"{element}/steps", element_steps, methods=["GET"])
    router.add_api_route(
        "/api/threads/{thread_id}/canvas/export", _export_route(state), methods=["POST"]
    )
    router.add_api_route("/api/threads/{thread_id}/canvas", get_canvas, methods=["GET"])
    router.add_api_route("/api/threads/{thread_id}/canvas", put_canvas, methods=["PUT"])
    router.add_api_route("/api/threads/{thread_id}/dashboard", get_dashboard, methods=["GET"])
    return router


def _save_canvas(
    file: Path, path: str, body: CanvasPlacement, scope: tools.WorkspaceScope
) -> JSONResponse:
    try:
        scope.resolve(str(file), write=True)
        with tools.document_files.reserve_files(file):
            if hashlib.sha256(file.read_bytes()).hexdigest() != body.revision:
                raise OSError("Stale canvas")
            canvas = place_on_canvas(file, body.boards, body.notes, body.variables)
    except OSError:
        return JSONResponse(
            {"error": "The canvas changed or could not be saved. Reload it and retry."},
            status_code=409,
        )
    except CanvasError:
        return JSONResponse({"error": "The canvas file could not be read"}, status_code=422)
    return JSONResponse(_with_board_paths(path, file, canvas))

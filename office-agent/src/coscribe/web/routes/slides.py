"""The Slides panel's routes: a deck built from pages, one slide of it as an SVG (decision 0016),
its downloads, its comments, and the editor's reads and saves of one slide."""

from __future__ import annotations

import asyncio
import sqlite3
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import Annotated, Any
from urllib.parse import quote

from fastapi import APIRouter, Form, Request, UploadFile
from fastapi.responses import JSONResponse, Response

from ...tools import (
    CommentNotFound,
    DeckChangedError,
    DesignSystemStore,
    ImportedSlides,
    NotBuiltFromPages,
    SectionError,
    SlideChanged,
    add_comment,
    add_slide_asset,
    as_deck_design_system,
    deck_basic_fonts,
    deck_history,
    deck_html,
    deck_pdf,
    delete_comment,
    delete_slide,
    design_system,
    duplicate_slide,
    foreign_slide_svg,
    insert_slide,
    move_slide,
    read_comments,
    read_deck,
    reply_to_comment,
    resolve_comment,
    save_slide,
    slide_parts,
    slide_svg,
    step_history,
)
from ..comment_author import person_name, reply_author
from ..doc_drafts import read_drafts, store_draft
from ..preview_revision import read_preview
from ..schemas import (
    SlideArrange,
    SlideCommentNew,
    SlideCommentReply,
    SlideCommentState,
    SlideDraftSave,
    SlideHistoryStep,
    SlideIconSave,
    SlideSave,
)
from ..state import AppState

# The SVG is drawn by the panel as an image, which runs nothing; this keeps it inert too when
# it is opened on its own, since it is served from the app's origin.
_SVG_HEADERS = {
    "Content-Security-Policy": "default-src 'none'; img-src data:; style-src 'unsafe-inline'",
    "X-Content-Type-Options": "nosniff",
    "Cache-Control": "no-store",
}

# Fixed messages: a parser's own text can carry paths and internals, and the panel only needs to
# say what to do.
_NOT_BUILT = "This presentation was not built from slide pages"
_UNREADABLE = "This presentation or one of its pages could not be read"
_CHANGED = "This slide changed. Reopen the presentation to review it before editing."
_DECK_CHANGED = (
    "The presentation, its pages or its history changed. "
    "Reopen the presentation to review those changes before editing."
)
_REFUSED = "The slide could not be saved as it is"
# Read one byte past the engine's limit, so a larger file is refused without being read whole.
_MAX_PICTURE = 15 * 1024 * 1024
_NOT_A_PICTURE = "Pictures are PNG, JPEG, GIF or WebP files of 15 MB at most"


_PPTX = "application/vnd.openxmlformats-officedocument.presentationml.presentation"
# Each download: its file-name ending, its type, and how it is made from the deck and workspace.
_EXPORTS: dict[str, tuple[str, str, Callable[[Path, Path], bytes | str]]] = {
    "pdf": (".pdf", "application/pdf", deck_pdf),
    "html": (".html", "text/html; charset=utf-8", deck_html),
    "pptx-basic": (" (basic fonts).pptx", _PPTX, lambda deck, _workspace: deck_basic_fonts(deck)),
}


def router(state: AppState) -> APIRouter:
    router = APIRouter()

    async def get_slides(thread_id: str, path: str) -> Any:
        found = await _deck_file(state, thread_id, path)
        if found is None:
            return _no_deck(path)
        deck = await _run(read_preview, read_deck, *found)
        if isinstance(deck, Response) and deck.status_code == 409:
            imported = await _run(
                read_preview, ImportedSlides.read, found[0], state.settings.state_dir, thread_id
            )
            if isinstance(imported, dict) and not await _deck_file(
                state, thread_id, path, write=True
            ):
                imported.pop("native", None)
            return imported or deck
        if isinstance(deck, dict) and not await _deck_file(state, thread_id, path, write=True):
            deck["draftReadOnly"] = True
        return deck

    async def get_slide_svg(thread_id: str, index: int, path: str, request: Request) -> Response:
        found = await _deck_file(state, thread_id, path)
        if found is None:
            return _no_deck(path)
        # Older clients use v only to trigger a fresh load. A picture revision, unlike
        # that request key, promises that the response was drawn from those exact inputs.
        key = request.query_params.get("v", "")
        revision = key.removeprefix("picture:") if key.startswith("picture:") else None
        svg = await _run(slide_svg, found[0], index, found[1], revision)
        if revision is None and isinstance(svg, Response) and svg.status_code == 409:
            svg = await _run(foreign_slide_svg, found[0], index, state.settings.state_dir)
        if isinstance(svg, Response):
            return svg
        return Response(svg, media_type="image/svg+xml", headers=_SVG_HEADERS)

    async def export_slides(thread_id: str, path: str, format: str) -> Response:
        found = await _deck_file(state, thread_id, path)
        if found is None:
            return _no_deck(path)
        if format not in _EXPORTS:
            return JSONResponse({"error": f"No export {format!r}"}, status_code=400)
        suffix, media_type, export = _EXPORTS[format]
        data = await _run(export, *found)
        if isinstance(data, Response):
            return data
        name = f"{found[0].stem}{suffix}"
        return Response(
            data,
            media_type=media_type,
            headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"},
        )

    _draft_routes(router, state)
    _comment_routes(router, state)
    _edit_routes(router, state)
    router.add_api_route("/api/threads/{thread_id}/slides", get_slides, methods=["GET"])
    router.add_api_route("/api/threads/{thread_id}/slides/export", export_slides, methods=["GET"])
    router.add_api_route(
        "/api/threads/{thread_id}/slides/{index}/svg", get_slide_svg, methods=["GET"]
    )
    return router


def _draft_routes(router: APIRouter, state: AppState) -> None:
    base = "/api/threads/{thread_id}/slides/drafts"

    async def get_slide_drafts(thread_id: str, path: str) -> JSONResponse:
        found = await _deck_file(state, thread_id, path)
        if not found:
            return _no_deck(path)
        try:
            db = state.thread_files.doc_drafts_path(thread_id)
            drafts = await asyncio.to_thread(read_drafts, db, found[0])
            return JSONResponse(drafts, headers={"Cache-Control": "no-store"})
        except (OSError, sqlite3.Error, ValueError):
            return JSONResponse({"error": "Could not read private drafts"}, status_code=503)

    async def put_slide_draft(thread_id: str, body: SlideDraftSave) -> JSONResponse:
        found = await _deck_file(state, thread_id, body.path, write=True)
        if not found:
            return _no_deck(body.path)
        try:
            db = state.thread_files.doc_drafts_path(thread_id)
            accepted = await asyncio.to_thread(store_draft, db, found[0], body)
            return JSONResponse({"accepted": accepted})
        except (OSError, sqlite3.Error, ValueError):
            return JSONResponse({"error": "Could not keep a private draft"}, status_code=503)

    router.add_api_route(base, get_slide_drafts, methods=["GET"])
    router.add_api_route(base, put_slide_draft, methods=["PUT"])


def _comment_routes(router: APIRouter, state: AppState) -> None:
    """The deck's comments: read them, add one, reply, resolve or reopen, delete."""
    base = "/api/threads/{thread_id}/slides/comments"

    async def get_comments(thread_id: str, path: str) -> Any:
        found = await _deck_file(state, thread_id, path)
        return _no_deck(path) if found is None else await _run(read_comments, found[0])

    async def post_comment(thread_id: str, body: SlideCommentNew) -> Any:
        found = await _deck_file(state, thread_id, body.path)
        if found is None:
            return _no_deck(body.path)
        fields = body.model_dump(exclude={"path"})
        return await _run(lambda: add_comment(found[0], author=person_name(), **fields))

    async def post_reply(thread_id: str, comment_id: str, body: SlideCommentReply) -> Any:
        found = await _deck_file(state, thread_id, body.path)
        if found is None:
            return _no_deck(body.path)
        author = reply_author(body.from_coscribe)
        return await _run(lambda: reply_to_comment(found[0], comment_id, text=body.text, **author))

    async def post_state(thread_id: str, comment_id: str, body: SlideCommentState) -> Any:
        found = await _deck_file(state, thread_id, body.path)
        if found is None:
            return _no_deck(body.path)
        done = await _run(resolve_comment, found[0], comment_id, body.resolved)
        return done if isinstance(done, Response) else {"resolved": body.resolved}

    async def remove_comment(thread_id: str, comment_id: str, path: str) -> Any:
        found = await _deck_file(state, thread_id, path)
        if found is None:
            return _no_deck(path)
        done = await _run(delete_comment, found[0], comment_id)
        return done if isinstance(done, Response) else {"deleted": comment_id}

    router.add_api_route(base, get_comments, methods=["GET"])
    router.add_api_route(base, post_comment, methods=["POST"])
    router.add_api_route(f"{base}/{{comment_id}}/replies", post_reply, methods=["POST"])
    router.add_api_route(f"{base}/{{comment_id}}", post_state, methods=["POST"])
    router.add_api_route(f"{base}/{{comment_id}}", remove_comment, methods=["DELETE"])


def _native_routes(router: APIRouter, state: AppState) -> None:
    async def post_native(
        thread_id: str,
        path: Annotated[str, Form()],
        version: Annotated[str, Form()],
        slide_id: Annotated[int, Form()],
        action: Annotated[str, Form()],
        target: Annotated[int, Form()] = 0,
        value: Annotated[str, Form()] = "",
        file: UploadFile | None = None,
    ) -> Any:
        found = await _deck_file(state, thread_id, path, write=True)
        if not found:
            return _no_deck(path)
        image = await file.read(_MAX_PICTURE + 1) if file else b""
        try:
            return await asyncio.to_thread(
                ImportedSlides.edit,
                found[0],
                thread_id,
                version,
                slide_id,
                target,
                action,
                value,
                image,
            )
        except SlideChanged:
            return JSONResponse(
                {"error": "Presentation changed. Reopen it before editing."}, status_code=409
            )
        except PermissionError:
            return JSONResponse(
                {"error": "Close the presentation in PowerPoint and try again."}, status_code=409
            )
        except (OSError, ValueError, RuntimeError, KeyError, SyntaxError, zipfile.BadZipFile):
            return JSONResponse(
                {"error": "Cannot apply this edit. The original file was kept."}, status_code=400
            )

    router.add_api_route("/api/threads/{thread_id}/slides/native", post_native, methods=["POST"])


def _page_routes(router: APIRouter, state: AppState) -> None:
    base = "/api/threads/{thread_id}/slides/{index}"

    async def get_parts(
        thread_id: str, index: int, path: str, include_selection: bool = False
    ) -> Any:
        found = await _deck_file(state, thread_id, path)
        if found is None:
            return _no_deck(path)
        return await _run(
            lambda: slide_parts(
                found[0], index, found[1], bind_objects=True, include_selection=include_selection
            )
        )

    async def put_icon(thread_id: str, index: int, body: SlideIconSave) -> Any:
        found = await _deck_file(state, thread_id, body.path, write=True)
        if found is None:
            return _no_deck(body.path)
        deck, root = found
        return await _run(
            lambda: save_slide(
                deck,
                index,
                resource_root=root,
                version=body.version,
                icon={
                    "revision": body.revision,
                    "key": body.key,
                    "action": body.action,
                    "x": body.x,
                    "y": body.y,
                    "color": body.color,
                },
            )
        )

    async def put_source(thread_id: str, index: int, body: SlideSave) -> Any:
        found = await _deck_file(state, thread_id, body.path, write=True)
        if found is None:
            return _no_deck(body.path)
        deck, root = found
        return await _run(
            lambda: save_slide(
                deck,
                index,
                source=body.source,
                version=body.version,
                resource_root=root,
                removed_ids=body.removed_ids,
            )
        )

    router.add_api_route(f"{base}/parts", get_parts, methods=["GET"])
    router.add_api_route(f"{base}/icon", put_icon, methods=["PUT"])
    router.add_api_route(f"{base}/source", put_source, methods=["PUT"])


def _edit_routes(router: APIRouter, state: AppState) -> None:
    _page_routes(router, state)

    async def post_asset(
        thread_id: str,
        file: UploadFile,
        path: Annotated[str, Form()],
        index: Annotated[int, Form()],
        version: Annotated[str, Form()],
    ) -> Any:
        data = await file.read(_MAX_PICTURE + 1)
        found = await _deck_file(state, thread_id, path, write=True)
        if found is None:
            return _no_deck(path)

        return await _run(_upload_picture, found[0], file.filename or "", data, index, version)

    async def post_arrange(thread_id: str, body: SlideArrange) -> Any:
        found = await _deck_file(state, thread_id, body.path, write=True)
        if found is None:
            return _no_deck(body.path)
        deck, root = found
        receipt: dict[str, list[str]] = {}
        jobs = {
            "insert": lambda: insert_slide(
                deck,
                body.index,
                body.source,
                resource_root=root,
                version=body.version,
                receipt=receipt,
            ),
            "duplicate": lambda: duplicate_slide(
                deck, body.index, resource_root=root, version=body.version, receipt=receipt
            ),
            "move": lambda: move_slide(
                deck, body.index, body.to, resource_root=root, version=body.version, receipt=receipt
            ),
            "delete": lambda: delete_slide(
                deck, body.index, resource_root=root, version=body.version, receipt=receipt
            ),
        }
        index = await _run(jobs[body.action])
        return index if isinstance(index, Response) else {"index": index, "receipt": receipt}

    async def get_history(thread_id: str, path: str) -> Any:
        found = await _deck_file(state, thread_id, path)
        return _no_deck(path) if found is None else await _run(deck_history, found[0])

    async def post_history(thread_id: str, body: SlideHistoryStep) -> Any:
        found = await _deck_file(state, thread_id, body.path, write=True)
        if found is None:
            return _no_deck(body.path)
        deck, root = found
        direction = 1 if body.action == "redo" else -1
        discard = body.action == "discard"
        return await _run(
            lambda: step_history(
                deck, direction, resource_root=root, discard=discard, version=body.version
            )
        )

    async def get_design_system(thread_id: str, path: str) -> Any:
        found = await _deck_file(state, thread_id, path)
        if found is None:
            return _no_deck(path)
        # The deck of a conversation that started with a library system begins as a copy of it.
        chosen = DesignSystemStore(state.settings.state_dir).chosen_for_thread(thread_id)
        seed = as_deck_design_system(chosen) if chosen else None
        return await _run(design_system, found[0], seed)

    router.add_api_route(
        "/api/threads/{thread_id}/slides/design-system", get_design_system, methods=["GET"]
    )
    _native_routes(router, state)
    history = "/api/threads/{thread_id}/slides/history"
    router.add_api_route(history, get_history, methods=["GET"])
    router.add_api_route(history, post_history, methods=["POST"])
    router.add_api_route("/api/threads/{thread_id}/slides/arrange", post_arrange, methods=["POST"])
    router.add_api_route("/api/threads/{thread_id}/slides/assets", post_asset, methods=["POST"])


async def _deck_file(
    state: AppState, thread_id: str, path: str, *, write: bool = False
) -> tuple[Path, Path] | None:
    """The deck and the workspace it may draw pictures from, when `path` is a .pptx there."""
    try:
        scope = (await state.get_session(thread_id)).workspace_scope()
        deck = scope.resolve(path, write=write)
    except (PermissionError, OSError, ValueError):
        return None
    if not deck.is_file() or deck.suffix.lower() != ".pptx":
        return None
    return deck, Path(scope.root)


def _no_deck(path: str) -> JSONResponse:
    return JSONResponse({"error": f"No deck {path!r}"}, status_code=404)


async def _run(job: Callable[..., Any], *args: Any) -> Any:
    """`job` off the event loop, or the response its failure gets."""
    try:
        return await asyncio.to_thread(job, *args)
    except CommentNotFound:
        return JSONResponse({"error": "No such comment"}, status_code=404)
    except IndexError:
        return JSONResponse({"error": "No such slide"}, status_code=404)
    except NotBuiltFromPages:
        return JSONResponse({"error": _NOT_BUILT, "built": False}, status_code=409)
    except SlideChanged:
        return JSONResponse({"error": _CHANGED, "changed": "slide"}, status_code=409)
    except DeckChangedError:
        return JSONResponse({"error": _DECK_CHANGED, "changed": "deck"}, status_code=409)
    except SectionError as error:
        detail: dict[str, str | int] = {"error": error.user_message or _REFUSED}
        if error.reason:
            detail["reason"] = error.reason
        if error.slide is not None:
            detail["slide"] = error.slide
        return JSONResponse(detail, status_code=400)
    except OSError:
        return JSONResponse(
            {"error": "Cannot access the presentation. Check file permissions and disk space."},
            status_code=503,
        )
    except (ValueError, SyntaxError, zipfile.BadZipFile):
        return JSONResponse({"error": _UNREADABLE}, status_code=400)


def _upload_picture(deck: Path, name: str, data: bytes, index: int, version: str) -> Any:
    try:
        return add_slide_asset(deck, name, data, index=index, version=version)
    except ValueError:
        return JSONResponse({"error": _NOT_A_PICTURE}, status_code=400)

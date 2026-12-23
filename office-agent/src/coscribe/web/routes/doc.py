"""The Doc editor's routes: a markdown Doc read as blocks, the changed blocks saved back, the
versions the editor kept, and its comments (decision 0025). A Word file has its own routes
(`docs.py`)."""

from __future__ import annotations

import asyncio
import errno
import getpass
import sqlite3
from collections.abc import Callable
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Form, UploadFile
from fastapi.responses import JSONResponse, Response

from ...tools import (
    DocAssetRefused,
    DocBlocksRefused,
    DocCommentNotFound,
    DocCommentRefused,
    DocFileChanged,
    DocVersionGone,
    NotADoc,
    add_doc_asset,
    add_doc_comment,
    delete_doc_comment,
    docx_from_markdown,
    docx_markdown,
    edit_doc_comment,
    mark_doc_comment_sent,
    read_doc_asset,
    read_doc_comments,
    read_doc_file,
    remember_doc_before_edit,
    remember_doc_version,
    reply_to_doc_comment,
    resolve_doc_comment,
    restore_doc_version,
    save_doc_edits,
)
from ..doc_drafts import read_drafts, store_draft
from ..schemas import (
    DocCommentNew,
    DocCommentReply,
    DocCommentState,
    DocCommentText,
    DocDraftSave,
    DocExport,
    DocFileSave,
    DocRestore,
)
from ..state import AppState

# Fixed texts: a parser's own message can carry paths and internals.
_NO_DOC = "No Doc at that path"
_UNREADABLE = "This Doc could not be read"
_GONE = "That version is no longer kept"
_DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
_REFUSED_ASSET = {
    "too_big": "A picture is 8 MB at most",
    "not_a_picture": "That file is not a picture",
    "format": "Pictures are PNG, JPEG, GIF or WebP files",
}
_CHANGED = "This Doc changed since it was opened. Review the latest version before saving again."
# The texts of a refused comment: written here, so no exception's own text reaches the client.
_REFUSED_COMMENT = {
    "no_block": "There is no such block",
    "empty": "A comment needs some text",
    "moved": "This part of the document changed. Reload it, then comment again",
    "too_long": "A comment holds 4000 characters at most",
}


async def _doc_file(state: AppState, thread_id: str, path: str, *, write: bool) -> Path | None:
    try:
        file = (await state.get_session(thread_id)).workspace_scope().resolve(path, write=write)
    except (PermissionError, OSError, ValueError):
        return None
    return file if file.is_file() and file.suffix.lower() == ".md" else None


def _read_route(router: APIRouter, state: AppState) -> None:
    async def get_blocks(thread_id: str, path: str) -> JSONResponse:
        file = await _doc_file(state, thread_id, path, write=False)
        if file is None:
            return JSONResponse({"error": _NO_DOC}, status_code=404)
        try:
            read = await asyncio.to_thread(read_doc_file, file)
            await asyncio.to_thread(remember_doc_version, file, "seen")
            return JSONResponse(read)
        except NotADoc:
            return JSONResponse({"error": _NO_DOC}, status_code=404)
        except Exception:  # a file that is not text raises more than one kind of error
            return JSONResponse({"error": _UNREADABLE}, status_code=422)

    router.add_api_route("/api/threads/{thread_id}/doc/blocks", get_blocks, methods=["GET"])


def _save_route(router: APIRouter, state: AppState) -> None:
    async def put_blocks(thread_id: str, body: DocFileSave) -> JSONResponse:
        file = await _doc_file(state, thread_id, body.path, write=True)
        if file is None:
            return JSONResponse({"error": _NO_DOC}, status_code=404)
        try:
            # The file as it is before the first save since coscribe was told, to tell it later.
            await asyncio.to_thread(remember_doc_before_edit, file, state.settings.state_dir)
            saved = await asyncio.to_thread(save_doc_edits, file, body.version, body.edits)
        except NotADoc:
            return JSONResponse({"error": _NO_DOC}, status_code=404)
        except DocFileChanged:
            return JSONResponse({"error": _CHANGED, "changed": True}, status_code=409)
        except DocBlocksRefused as refused:
            return JSONResponse({"error": refused.args[0]}, status_code=400)
        except OSError as error:
            action = "Free some disk space" if error.errno == errno.ENOSPC else "Check file access"
            return JSONResponse(
                {
                    "error": f"Save unconfirmed. {action}, reopen the Doc and retry your draft."
                },
                status_code=422,
            )
        except Exception:
            return JSONResponse({"error": _UNREADABLE}, status_code=422)
        return JSONResponse(saved)

    router.add_api_route("/api/threads/{thread_id}/doc/blocks", put_blocks, methods=["PUT"])


def _draft_routes(router: APIRouter, state: AppState) -> None:
    base = "/api/threads/{thread_id}/doc/drafts"

    async def get_doc_drafts(thread_id: str, path: str) -> JSONResponse:
        file = await _doc_file(state, thread_id, path, write=False)
        if file is None:
            return JSONResponse({"error": _NO_DOC}, status_code=404)
        try:
            db = state.thread_files.doc_drafts_path(thread_id)
            drafts = await asyncio.to_thread(read_drafts, db, file)
            return JSONResponse(drafts, headers={"Cache-Control": "no-store"})
        except (OSError, sqlite3.Error, ValueError):
            return JSONResponse({"error": "Could not read private drafts"}, status_code=503)

    async def put_doc_draft(thread_id: str, body: DocDraftSave) -> JSONResponse:
        file = await _doc_file(state, thread_id, body.path, write=True)
        if file is None:
            return JSONResponse({"error": _NO_DOC}, status_code=404)
        try:
            db = state.thread_files.doc_drafts_path(thread_id)
            accepted = await asyncio.to_thread(store_draft, db, file, body)
            return JSONResponse({"accepted": accepted})
        except (OSError, sqlite3.Error, ValueError):
            return JSONResponse({"error": "Could not keep a private draft"}, status_code=503)

    router.add_api_route(base, get_doc_drafts, methods=["GET"])
    router.add_api_route(base, put_doc_draft, methods=["PUT"])


def _restore_route(router: APIRouter, state: AppState) -> None:
    async def restore(thread_id: str, body: DocRestore) -> JSONResponse:
        file = await _doc_file(state, thread_id, body.path, write=True)
        if file is None:
            return JSONResponse({"error": _NO_DOC}, status_code=404)
        try:
            restored = await asyncio.to_thread(restore_doc_version, file, body.version, body.to)
        except DocFileChanged:
            return JSONResponse({"error": _CHANGED, "changed": True}, status_code=409)
        except DocVersionGone:
            return JSONResponse({"error": _GONE}, status_code=404)
        except Exception:
            return JSONResponse({"error": _UNREADABLE}, status_code=422)
        return JSONResponse(restored)

    router.add_api_route("/api/threads/{thread_id}/doc/restore", restore, methods=["POST"])


def _author() -> str:
    # Word names a reviewer after the computer's user until one is set; comments do the same.
    return getpass.getuser()


async def _run(job: Callable[..., Any], *args: Any) -> Any:
    """`job` off the event loop, or the response its failure gets."""
    try:
        return await asyncio.to_thread(job, *args)
    except DocCommentNotFound:
        return JSONResponse({"error": "No such comment"}, status_code=404)
    except NotADoc:
        return JSONResponse({"error": _NO_DOC}, status_code=404)
    except DocCommentRefused as refused:
        return JSONResponse(
            {"error": _REFUSED_COMMENT.get(refused.code, "That comment cannot be made")},
            status_code=400,
        )
    except (ValueError, OSError):  # a file that is not text: its parser's message is not shown
        return JSONResponse({"error": _UNREADABLE}, status_code=422)


def _export_route(router: APIRouter, state: AppState) -> None:
    """The Doc as a Word file, made for the download and kept nowhere."""

    async def export(thread_id: str, body: DocExport) -> Response:
        file = await _doc_file(state, thread_id, body.path, write=False)
        if file is None:
            return JSONResponse({"error": _NO_DOC}, status_code=404)
        try:
            data = await asyncio.to_thread(_word_file, file, body.version)
        except DocFileChanged:
            return JSONResponse(
                {"error": "Word export stopped. The saved document changed. Reload and try again."},
                status_code=409,
            )
        except NotADoc:
            return JSONResponse({"error": _NO_DOC}, status_code=404)
        except Exception:
            return JSONResponse({"error": _UNREADABLE}, status_code=422)
        return Response(data, media_type=_DOCX, headers={"Cache-Control": "no-store"})

    router.add_api_route("/api/threads/{thread_id}/doc/export", export, methods=["POST"])


def _word_file(file: Path, version: str | None) -> bytes:
    from secrets import token_hex
    from urllib.parse import unquote

    pictures: dict[str, tuple[bytes, str]] = {}

    def picture(src: str, alt: str) -> str | None:
        try:
            asset = read_doc_asset(file, unquote(src))
        except OSError:
            return None
        if asset is None:
            return None
        marker = f"§picture:{token_hex(16)}§"
        pictures[marker] = (asset[0], alt)
        return marker

    content = docx_markdown(file, expected=version, picture=picture)
    return docx_from_markdown(content, pictures=pictures)


def _asset_routes(router: APIRouter, state: AppState) -> None:
    """The Doc's pictures: add one, and read one back for the editor to show."""
    base = "/api/threads/{thread_id}/doc/asset"

    async def post_asset(thread_id: str, file: UploadFile, path: Annotated[str, Form()]) -> Any:
        found = await _doc_file(state, thread_id, path, write=True)
        if found is None:
            return JSONResponse({"error": _NO_DOC}, status_code=404)
        data = await file.read(8 * 1024 * 1024 + 1)
        try:
            return await asyncio.to_thread(add_doc_asset, found, file.filename or "", data)
        except DocAssetRefused as refused:
            text = _REFUSED_ASSET.get(refused.code, "That picture cannot be added")
            return JSONResponse({"error": text}, status_code=400)

    async def get_asset(thread_id: str, path: str, src: str) -> Any:
        found = await _doc_file(state, thread_id, path, write=False)
        picture = None if found is None else await asyncio.to_thread(read_doc_asset, found, src)
        if picture is None:
            return JSONResponse({"error": "No such picture"}, status_code=404)
        data, media_type = picture
        headers = {"Cache-Control": "private, max-age=3600", "X-Content-Type-Options": "nosniff"}
        return Response(data, media_type=media_type, headers=headers)

    router.add_api_route(base, post_asset, methods=["POST"])
    router.add_api_route(base, get_asset, methods=["GET"])


def _comment_routes(router: APIRouter, state: AppState) -> None:
    """The Doc's comments: read them, add one, reply, resolve or reopen, delete."""
    base = "/api/threads/{thread_id}/doc/comments"

    async def _file(thread_id: str, path: str) -> Path | JSONResponse:
        file = await _doc_file(state, thread_id, path, write=True)
        return JSONResponse({"error": _NO_DOC}, status_code=404) if file is None else file

    async def get_comments(thread_id: str, path: str) -> Any:
        file = await _file(thread_id, path)
        return file if isinstance(file, JSONResponse) else await _run(read_doc_comments, file)

    async def post_comment(thread_id: str, body: DocCommentNew) -> Any:
        file = await _file(thread_id, body.path)
        if isinstance(file, JSONResponse):
            return file
        return await _run(
            lambda: add_doc_comment(
                file,
                block=body.block,
                text=body.text,
                author=_author(),
                sent=body.sent,
                quote=body.quote,
                seen=body.block_text,
            )
        )

    async def post_reply(thread_id: str, comment_id: str, body: DocCommentReply) -> Any:
        file = await _file(thread_id, body.path)
        if isinstance(file, JSONResponse):
            return file
        author = "coscribe" if body.from_coscribe else _author()
        return await _run(
            lambda: reply_to_doc_comment(file, comment_id, text=body.text, author=author)
        )

    router.add_api_route(base, get_comments, methods=["GET"])
    router.add_api_route(base, post_comment, methods=["POST"])
    router.add_api_route(f"{base}/{{comment_id}}/replies", post_reply, methods=["POST"])


def _comment_edit_routes(router: APIRouter, state: AppState) -> None:
    """One comment: resolve, mark sent, change its words, delete."""
    base = "/api/threads/{thread_id}/doc/comments/{comment_id}"

    async def _file(thread_id: str, path: str) -> Path | JSONResponse:
        file = await _doc_file(state, thread_id, path, write=True)
        return JSONResponse({"error": _NO_DOC}, status_code=404) if file is None else file

    async def post_state(thread_id: str, comment_id: str, body: DocCommentState) -> Any:
        file = await _file(thread_id, body.path)
        if isinstance(file, JSONResponse):
            return file
        if body.resolved is not None:
            done = await _run(resolve_doc_comment, file, comment_id, body.resolved)
            if isinstance(done, JSONResponse):
                return done
        if body.sent:
            done = await _run(mark_doc_comment_sent, file, comment_id)
            if isinstance(done, JSONResponse):
                return done
        return {"resolved": body.resolved, "sent": body.sent}

    async def put_text(thread_id: str, comment_id: str, body: DocCommentText) -> Any:
        file = await _file(thread_id, body.path)
        if isinstance(file, JSONResponse):
            return file
        done = await _run(edit_doc_comment, file, comment_id, body.text)
        return done if isinstance(done, JSONResponse) else {"text": body.text}

    async def remove_comment(thread_id: str, comment_id: str, path: str) -> Any:
        file = await _file(thread_id, path)
        if isinstance(file, JSONResponse):
            return file
        done = await _run(delete_doc_comment, file, comment_id)
        return done if isinstance(done, JSONResponse) else {"deleted": comment_id}

    router.add_api_route(base, post_state, methods=["POST"])
    router.add_api_route(base, put_text, methods=["PUT"])
    router.add_api_route(base, remove_comment, methods=["DELETE"])


def router(state: AppState) -> APIRouter:
    router = APIRouter()
    _read_route(router, state)
    _save_route(router, state)
    _draft_routes(router, state)
    _restore_route(router, state)
    _export_route(router, state)
    _asset_routes(router, state)
    _comment_routes(router, state)
    _comment_edit_routes(router, state)
    return router

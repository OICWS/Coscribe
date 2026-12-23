"""Manage only the current conversation's primary folder. No API accepts a local path."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, Field

from ... import conversation
from ...thread_paths import is_thread_id
from ...tools import SCHEDULED_THREAD_PREFIX
from ..state import AppState


class MemoryVersion(BaseModel):
    workspace: str
    expected_revision: str


class MemoryPreferences(MemoryVersion):
    goal: str = Field(max_length=8_000)
    auto: bool = Field(strict=True)


class SaveNote(BaseModel):
    workspace: str
    expected_revision: str | None
    text: str = Field(max_length=131_072)


@contextmanager
def current_folder(
    state: AppState,
    thread_id: str,
    response: Response,
    workspace: str | None = None,
    *,
    write: bool = False,
) -> Iterator[conversation.workspace.WorkspacePanel]:
    """Validate grants on every operation, including links from a previous request."""
    response.headers["Cache-Control"] = "no-store"
    if not is_thread_id(thread_id) or thread_id.startswith(SCHEDULED_THREAD_PREFIX):
        raise HTTPException(403, "Open a conversation in this workspace.")
    scope = state.thread_files.query_scope(thread_id)
    if scope is None:
        raise HTTPException(403, "The workspace is unavailable.")
    try:
        session = state.sessions.get(thread_id)
        if session and not Path(session.workspace_root).samefile(scope.root):
            raise conversation.workspace.MemoryConflict("Workspace changed")
        store = conversation.workspace.WorkspacePanel(state.settings.state_dir, scope.root)
        if workspace is not None and store.memory.workspace != workspace:
            raise conversation.workspace.MemoryConflict("Workspace changed")
        if write and not store.memory.writable:
            raise PermissionError
        yield store
    except conversation.workspace.MemoryConflict as exc:
        raise HTTPException(409, "The folder or note changed. Reopen it to review.") from exc
    except PermissionError as exc:
        raise HTTPException(403, "The folder is unavailable.") from exc
    except FileNotFoundError as exc:
        raise HTTPException(404, "Note not found.") from exc
    except ValueError as exc:
        raise HTTPException(422, "Check the file name, contents and size.") from exc
    except OSError as exc:
        raise HTTPException(503, "The workspace could not be accessed.") from exc


def _view(store: conversation.workspace.WorkspacePanel) -> dict[str, Any]:
    return dict(store.memory.view(), writable=store.memory.writable)


class SaveRule(MemoryVersion):
    id: str | None
    rule: str = Field(max_length=540)
    verdict: str
    description: str = Field(max_length=500)


class DeleteRule(MemoryVersion):
    id: str


def router(state: AppState) -> APIRouter:
    routes = APIRouter(prefix="/api/threads/{thread_id}")

    def view(thread_id: str, response: Response) -> dict[str, Any]:
        with current_folder(state, thread_id, response) as store:
            return _view(store)

    def configure(thread_id: str, body: MemoryPreferences, response: Response) -> dict[str, Any]:
        with current_folder(state, thread_id, response, body.workspace, write=True) as store:
            store.memory.configure(body.goal, body.auto, body.expected_revision)
            return _view(store)

    def read(thread_id: str, file: str, workspace: str, response: Response) -> dict[str, Any]:
        with current_folder(state, thread_id, response, workspace) as store:
            return store.memory.read(file)

    def save(thread_id: str, file: str, body: SaveNote, response: Response) -> dict[str, Any]:
        with current_folder(state, thread_id, response, body.workspace, write=True) as store:
            return store.memory.save(file, body.text, body.expected_revision)

    def delete(
        thread_id: str, file: str, body: MemoryVersion, response: Response
    ) -> dict[str, bool]:
        with current_folder(state, thread_id, response, body.workspace, write=True) as store:
            store.memory.remove(file, body.expected_revision)
            return {"ok": True}

    def archive(thread_id: str, body: MemoryVersion, response: Response) -> dict[str, Any]:
        with current_folder(state, thread_id, response, body.workspace, write=True) as store:
            return store.memory.archive(body.expected_revision)

    routes.add_api_route("/memory", view, methods=["GET"])
    routes.add_api_route("/memory", configure, methods=["PUT"])
    routes.add_api_route("/memory/files/{file}", read, methods=["GET"])
    routes.add_api_route("/memory/files/{file}", save, methods=["PUT"])
    routes.add_api_route("/memory/files/{file}", delete, methods=["DELETE"])
    routes.add_api_route("/memory/archive", archive, methods=["POST"])

    def rules(thread_id: str, response: Response) -> dict[str, Any]:
        with current_folder(state, thread_id, response) as store:
            return dict(store.rules.view(), workspace=store.memory.workspace)

    def save_rule(thread_id: str, body: SaveRule, response: Response) -> dict[str, Any]:
        with current_folder(state, thread_id, response, body.workspace) as store:
            view = store.rules.save(
                body.expected_revision, body.id, body.rule, body.verdict, body.description
            )
            return dict(view, workspace=store.memory.workspace)

    def delete_rule(thread_id: str, body: DeleteRule, response: Response) -> dict[str, Any]:
        with current_folder(state, thread_id, response, body.workspace) as store:
            view = store.rules.remove(body.expected_revision, body.id)
            return dict(view, workspace=store.memory.workspace)

    routes.add_api_route("/rules", rules, methods=["GET"])
    routes.add_api_route("/rules", save_rule, methods=["PUT"])
    routes.add_api_route("/rules", delete_rule, methods=["DELETE"])
    return routes

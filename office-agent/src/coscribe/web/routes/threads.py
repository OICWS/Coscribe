"""Threads routes."""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Literal

from fastapi import (
    APIRouter,
    HTTPException,
    Request,
)
from fastapi.responses import FileResponse, JSONResponse, Response

from ... import file_history
from ...conversation import (
    OPENABLE_EXTENSIONS,
    ChatFiles,
    eval_candidate,
    failed_turns,
    find_turn,
    open_in_os,
    renamed_away,
)
from ...runtime import DEFAULT_ENVIRONMENT, Environments
from ...runtime_lg import AuditLog, CheckpointConversations
from ...thread_paths import is_thread_id
from ...tools import (
    SCHEDULED_THREAD_PREFIX,
    BackgroundTaskStore,
    SubAgentTaskStore,
    TaskToolkit,
    forget_finished_background_tasks,
    forget_finished_subagents,
    get_subagent_transcript,
    read_background_log,
    stop_background_task,
    stop_subagent_task,
)
from ...workflows import DraftFailed
from ..artifact_adoption import ArtifactAdoption
from ..schemas import (
    CompactThreshold,
    FailedTurnExport,
    FolderBriefRequest,
    GroupRename,
    OpenFileRequest,
    SideChatRequest,
    ThreadFork,
    ThreadMetaPatch,
    ThreadRename,
    ThreadSearch,
    WorkflowDraftRequest,
    WorkspaceNotesAccept,
)
from ..state import AppState

logger = logging.getLogger(__name__)

FOLDER_CHANGED = "The folder changed after its card was shown. Review it again."
SIDE_CHAT_FAILED = "The model could not answer. Try again, or check the model in Settings."
# Results a person would read; past them, another word finds the chat sooner.
SEARCH_LIMIT = 50


async def _threads_waiting_for_input(state: AppState) -> set[str]:
    """Threads whose latest checkpoint holds an unanswered interrupt: an
    approval, a question or a plan waiting on a person -- also after a
    restart, when no session is in memory."""
    checkpointer = state.checkpointer_holder["checkpointer"]
    await checkpointer.setup()  # see list_threads' identical comment
    cursor = await checkpointer.conn.execute(
        "SELECT DISTINCT w.thread_id FROM writes w JOIN "
        "(SELECT thread_id, MAX(checkpoint_id) AS cid FROM checkpoints "
        "WHERE checkpoint_ns = '' GROUP BY thread_id) c "
        "ON w.thread_id = c.thread_id AND w.checkpoint_id = c.cid "
        "WHERE w.checkpoint_ns = '' AND w.channel = '__interrupt__'"
    )
    return {row[0] for row in await cursor.fetchall()}


# The standard library's and the OS's own messages carry paths and internals, so the Word review
# routes answer with these instead; a ValueError is the review code's own message and stays.


def _thread_status(state: AppState, thread_id: str, waiting: set[str], meta: dict[str, Any]) -> str:
    """ "needs_input" | "working" | "ready" | "idle"."""
    session = state.sessions.get(thread_id)
    if thread_id in waiting:
        return "needs_input"
    if session is not None and session.turn_running:
        return "working"
    return "ready" if meta["unseen"] else "idle"


async def _thread_file(state: AppState, thread_id: str, path: str, *, current: bool) -> Path | None:
    """The file a conversation means by `path`, None when that one was renamed: another file may
    hold its old path since. `current` asks for whatever is at the path now."""
    try:
        session = await state.get_session(thread_id)
        scope = state.thread_files.review_scope(thread_id, session.workspace_scope())
        if scope is None:
            return None
        resolved = scope.resolve(path)
    except (PermissionError, OSError, ValueError):
        return None
    if not resolved.is_file():
        return None
    return None if not current and await renamed_away(session, resolved) else resolved


def _listing_routes(router: APIRouter, state: AppState) -> None:
    settings = state.settings
    _folders_of = state.thread_files.folders_of
    _title_sidecar_path = state.thread_files.title_sidecar_path
    checkpointer_holder = state.checkpointer_holder
    meta_store = state.meta_store
    sessions = state.sessions

    @router.get("/api/threads")
    async def list_threads() -> list[dict[str, Any]]:
        reader = CheckpointConversations(
            checkpointer_holder["checkpointer"], state.thread_files.query_scope
        )
        thread_ids = [tid for tid in await reader.thread_ids() if is_thread_id(tid)]
        pending = await asyncio.to_thread(file_history.pending_deletions, settings.state_dir)
        thread_ids.extend(
            sorted(tid for tid in pending.difference(thread_ids) if is_thread_id(tid))
        )
        waiting = await _threads_waiting_for_input(state)
        environment_of = Environments(settings.state_dir).assignments()
        summaries: list[dict[str, Any]] = []
        for thread_id in thread_ids:
            view = await reader.read(thread_id)
            preview = view.preview if view else ""
            workspace_root = next(iter(_folders_of(thread_id)), str(settings.workspace_root))
            title_sidecar = _title_sidecar_path(thread_id)
            if title_sidecar.is_file():
                preview = title_sidecar.read_text(encoding="utf-8").strip()
            if thread_id in pending:
                preview = "Deletion incomplete. Retry Delete. " + (preview or thread_id)
            meta = meta_store.get(thread_id)
            summaries.append(
                {
                    "thread_id": thread_id,
                    "updated_at": view.updated_at if view else None,
                    "message_count": len(view.messages) if view else 0,
                    "preview": preview[:200],
                    "workspace_root": workspace_root,
                    "environment": environment_of.get(thread_id, DEFAULT_ENVIRONMENT),
                    "group": meta["group"],
                    "archived": meta["archived"],
                    "status": _thread_status(state, thread_id, waiting, meta),
                }
            )
        _archive_inactive(state, summaries)
        summaries.sort(key=lambda s: s["updated_at"] or "", reverse=True)
        return summaries

    @router.get("/api/threads/status")
    async def threads_status() -> dict[str, Any]:
        """Just each conversation's status, cheap enough to poll."""
        waiting = await _threads_waiting_for_input(state)
        known = set(sessions) | waiting
        known |= {p.name.removesuffix(".meta.json") for p in settings.state_dir.glob("*.meta.json")}
        return {
            "statuses": {
                thread_id: _thread_status(state, thread_id, waiting, meta_store.get(thread_id))
                for thread_id in known
                if is_thread_id(thread_id) and not thread_id.startswith(SCHEDULED_THREAD_PREFIX)
            }
        }


def _search_route(router: APIRouter, state: AppState) -> None:
    async def search_threads(body: ThreadSearch) -> dict[str, Any]:
        """What was said in the listed conversations, for the ones that say `query`. A POST, so
        that the words searched for stay out of the addresses a log keeps."""
        reader = CheckpointConversations(
            state.checkpointer_holder["checkpointer"], state.thread_files.query_scope
        )
        wanted = [tid for tid in body.thread_ids if not tid.startswith(SCHEDULED_THREAD_PREFIX)]
        found, unreadable, more = await reader.search(body.query, wanted, limit=SEARCH_LIMIT)
        return {"results": [m._asdict() for m in found], "unreadable": unreadable, "more": more}

    router.add_api_route("/api/threads/search", search_threads, methods=["POST"])


def _archive_inactive(state: AppState, summaries: list[dict[str, Any]]) -> None:
    """Archives the conversations idle past the setting, as the sidebar lists them. One open in
    the server is left alone: it may have a turn or background work running."""
    days = state.settings.archive_inactive_days
    if not days:
        return
    cutoff = datetime.now(UTC) - timedelta(days=days)
    for summary in summaries:
        thread_id = summary["thread_id"]
        if (
            summary["archived"]
            or thread_id in state.sessions
            or summary["status"] != "idle"
            or state.meta_store.get(thread_id)["kept"]
        ):
            continue
        try:
            idle = datetime.fromisoformat(summary["updated_at"]) < cutoff
        except (TypeError, ValueError):
            continue
        if idle:
            state.meta_store.update(thread_id, archived=True)
            summary["archived"] = True


def _group_and_lifecycle_routes(router: APIRouter, state: AppState) -> None:
    meta_store = state.meta_store

    @router.get("/api/thread-groups")
    async def thread_groups() -> dict[str, Any]:
        return {"groups": meta_store.groups()}

    @router.post("/api/threads/{thread_id}/meta")
    async def patch_thread_meta(thread_id: str, payload: ThreadMetaPatch) -> JSONResponse:
        fields: dict[str, Any] = {}
        if payload.group is not None:
            try:
                named = payload.group.strip()
                fields["group"] = meta_store.add_group(named) if named else None
            except ValueError as exc:
                return JSONResponse({"error": str(exc)}, status_code=400)
        if payload.archived is not None:
            fields["archived"] = payload.archived
            fields["kept"] = not payload.archived
        if payload.closed_outputs is not None:
            fields["closed_outputs"] = {
                **meta_store.get(thread_id).get("closed_outputs", {}),
                **payload.closed_outputs,
            }
        meta = meta_store.update(thread_id, **fields)
        return JSONResponse({"thread_id": thread_id, **meta, "groups": meta_store.groups()})

    @router.post("/api/thread-groups/{name}/rename")
    async def rename_thread_group(name: str, payload: GroupRename) -> JSONResponse:
        try:
            renamed = meta_store.rename_group(name, payload.name)
        except KeyError:
            return JSONResponse({"error": f"No group {name!r}"}, status_code=404)
        except ValueError as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)
        return JSONResponse({"name": renamed, "groups": meta_store.groups()})

    @router.delete("/api/thread-groups/{name}")
    async def delete_thread_group(name: str) -> JSONResponse:
        try:
            meta_store.delete_group(name)
        except KeyError:
            return JSONResponse({"error": f"No group {name!r}"}, status_code=404)
        return JSONResponse({"groups": meta_store.groups()})


def _delete_and_rename_routes(router: APIRouter, state: AppState) -> None:
    settings = state.settings
    _title_sidecar_path = state.thread_files.title_sidecar_path
    checkpointer_holder = state.checkpointer_holder
    _delete_thread_data = state.delete_thread_data
    adoption = ArtifactAdoption(settings, state.thread_files, state.sessions, checkpointer_holder)
    chat_files = ChatFiles(
        settings.state_dir,
        adoption.registry,
        state.thread_files.workspace_scope,
        state.sessions,
        checkpointer_holder,
    )

    async def own_files(thread_id: str) -> JSONResponse:
        """What deleting the conversation with `files=trash` would move to the Recycle Bin."""
        listed = await chat_files.of(thread_id)
        try:
            revision = await asyncio.to_thread(chat_files.revision, listed)
        except OSError:
            return JSONResponse({"error": "The file list changed. Refresh it."}, status_code=409)
        return JSONResponse({"files": listed, "revision": revision})

    router.add_api_route("/api/threads/{thread_id}/own-files", own_files, methods=["GET"])

    @router.delete("/api/threads/{thread_id}")
    async def delete_thread(
        thread_id: str, files: Literal["keep", "trash"] = "keep", revision: str = ""
    ) -> JSONResponse:
        trashed: list[str] = []

        async def prepare() -> None:
            if files == "trash":
                try:
                    trashed.extend(await chat_files.trash(thread_id, revision))
                except ChatFiles.IncompleteTrash as exc:
                    trashed.extend(exc.moved)
                    raise HTTPException(503, "Deletion incomplete. Retry deletion.") from exc
                except OSError as exc:
                    raise HTTPException(409, "The files changed. Review the list again.") from exc
            await adoption.adopt([thread_id])

        try:
            existed = await _delete_thread_data(thread_id, prepare)
        except HTTPException as exc:
            if exc.status_code == 409 or trashed:
                return JSONResponse(
                    {"error": exc.detail, "detail": exc.detail, "trashed": trashed}, exc.status_code
                )
            raise
        if not existed:
            return JSONResponse({"error": f"No thread {thread_id!r}"}, status_code=404)
        return JSONResponse({"deleted": thread_id, "trashed": trashed})

    @router.post("/api/threads/{thread_id}/rename")
    async def rename_thread(thread_id: str, payload: ThreadRename) -> JSONResponse:
        title = payload.title.strip()
        if not title:
            return JSONResponse({"error": "title cannot be blank"}, status_code=400)
        checkpointer = checkpointer_holder["checkpointer"]
        await checkpointer.setup()  # see list_threads' identical comment
        cursor = await checkpointer.conn.execute(
            "SELECT 1 FROM checkpoints WHERE thread_id = ? LIMIT 1", (thread_id,)
        )
        if await cursor.fetchone() is None:
            return JSONResponse({"error": f"No thread {thread_id!r}"}, status_code=404)
        settings.state_dir.mkdir(parents=True, exist_ok=True)
        _title_sidecar_path(thread_id).write_text(title[:200], encoding="utf-8")
        return JSONResponse({"thread_id": thread_id, "title": title[:200]})


def _fork_route(router: APIRouter, state: AppState) -> None:
    checkpointer_holder = state.checkpointer_holder

    async def taken(thread_id: str) -> bool:
        checkpointer = checkpointer_holder["checkpointer"]
        await checkpointer.setup()  # see list_threads' identical comment
        cursor = await checkpointer.conn.execute(
            "SELECT 1 FROM checkpoints WHERE thread_id = ? LIMIT 1", (thread_id,)
        )
        return await cursor.fetchone() is not None

    async def fork_thread(thread_id: str, payload: ThreadFork) -> JSONResponse:
        title = payload.title.strip()
        if not title:
            return JSONResponse({"error": "title cannot be blank"}, status_code=400)
        # A task run's folders come from its task, which a copy would not have.
        if thread_id.startswith(SCHEDULED_THREAD_PREFIX):
            return JSONResponse({"error": "A task's run can't be forked."}, status_code=400)
        if file_history.closing_chat(state.settings.state_dir, thread_id):
            return JSONResponse({"error": "Conversation is closing"}, 409)
        source = file_history.FileRequest(state.settings.state_dir, thread_id, "fork")
        if not await taken(thread_id):
            return JSONResponse({"error": f"No thread {thread_id!r}"}, status_code=404)
        # The app's own ids are 8 hex characters too (nav.ts' startNewThread).
        fork_id = uuid.uuid4().hex[:8]
        while await taken(fork_id):
            fork_id = uuid.uuid4().hex[:8]
        target = file_history.FileRequest(state.settings.state_dir, fork_id, "fork")
        if fork_id in await asyncio.to_thread(file_history.pending_deletions, target.state):
            return JSONResponse({"error": "Conversation cleanup pending"}, 409)
        try:
            with file_history.operation(source), file_history.operation(target):
                return await copy_chat(thread_id, fork_id, title)
        except ValueError:
            if file_history.closing_chat(source.state, thread_id):
                return JSONResponse({"error": "Conversation is closing"}, 409)
            raise

    async def copy_chat(thread_id: str, fork_id: str, title: str) -> JSONResponse:
        refused = await (await state.get_session_async(thread_id)).fork_into(fork_id)
        if refused is not None:
            return JSONResponse({"error": refused}, status_code=409)
        state.thread_files.copy_for_fork(thread_id, fork_id, title)
        group = state.meta_store.get(thread_id)["group"]
        if group:
            state.meta_store.update(fork_id, group=group)
        return JSONResponse({"thread_id": fork_id, "title": title[:200]})

    router.add_api_route("/api/threads/{thread_id}/fork", fork_thread, methods=["POST"])


def _task_and_draft_routes(router: APIRouter, state: AppState) -> None:
    settings = state.settings
    _get_session = state.get_session
    _get_session_async = state.get_session_async

    @router.get("/api/threads/{thread_id}/tasks")
    async def get_tasks(thread_id: str) -> list[dict[str, Any]]:
        return TaskToolkit(thread_id, settings.state_dir).list_tasks()

    @router.get("/api/threads/{thread_id}/activity")
    async def get_thread_activity(thread_id: str) -> dict[str, Any]:
        session = await _get_session(thread_id)
        activity = await session.get_activity(
            lambda scope: state.thread_files.review_scope(thread_id, scope)
        )
        activity.pop("renamed", None)
        return {
            "tasks": TaskToolkit(thread_id, settings.state_dir).list_tasks(),
            **activity,
            "closed_outputs": state.meta_store.get(thread_id).get("closed_outputs", {}),
            "approvals": await asyncio.to_thread(AuditLog(settings.state_dir).summary, thread_id),
        }

    async def reread_folder_brief(
        thread_id: str, body: FolderBriefRequest
    ) -> dict[str, Any] | JSONResponse:
        """Writes the brief of one of the conversation's folders again."""
        session = await _get_session(thread_id)
        folder = next((f for f in session._assembly.folders() if str(f) == body.path), None)
        if folder is None:
            return JSONResponse({"error": "Not a folder of this conversation"}, status_code=404)
        return await session._assembly.folder_briefs.reread(folder)

    router.add_api_route(
        "/api/threads/{thread_id}/folder-brief",
        reread_folder_brief,
        methods=["POST"],
        response_model=None,
    )

    async def accept_workspace_notes(
        thread_id: str, body: WorkspaceNotesAccept
    ) -> dict[str, Any] | JSONResponse:
        """The person accepts the notes and skills one of the conversation's folders keeps in
        `.coscribe/`, as their card shows them (decisions 0044 and 0108)."""
        session = await _get_session(thread_id)
        folder = next((f for f in session._assembly.folders() if str(f) == body.path), None)
        if folder is None:
            return JSONResponse({"error": "Not a folder of this conversation"}, status_code=404)
        folders = session._assembly.workspace_folders
        try:
            accepted = folders.accept(folder, body.revision)
        except folders.Conflict:
            now = {"error": FOLDER_CHANGED, "workspace": folders.shown(folder)}
            return JSONResponse(now, status_code=409)
        await state.prepare_workspace_connectors(session)
        return {"workspace": accepted}

    router.add_api_route(
        "/api/threads/{thread_id}/workspace-notes",
        accept_workspace_notes,
        methods=["POST"],
        response_model=None,
    )

    async def export_thread(thread_id: str) -> Response:
        text = await (await _get_session_async(thread_id))._history.export_markdown()
        name = f"conversation-{thread_id[:8]}.md"
        return Response(
            text,
            media_type="text/markdown; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{name}"'},
        )

    router.add_api_route("/api/threads/{thread_id}/export", export_thread, methods=["GET"])

    async def side_chat(thread_id: str, body: SideChatRequest) -> JSONResponse:
        if body.messages[-1].role != "user":
            return JSONResponse({"error": "The last message must be the question."}, 400)
        session = await _get_session_async(thread_id)
        messages = [m.model_dump() for m in body.messages]
        try:
            answer = await session._history.answer_side_question(messages)
        except Exception:
            logger.warning("side chat for %s failed", thread_id, exc_info=True)
            return JSONResponse({"error": SIDE_CHAT_FAILED}, 502)
        return JSONResponse({"text": answer})

    router.add_api_route("/api/threads/{thread_id}/side-chat", side_chat, methods=["POST"])

    @router.post("/api/threads/{thread_id}/workflow-draft")
    async def draft_thread_workflow(
        thread_id: str, body: WorkflowDraftRequest | None = None
    ) -> JSONResponse:
        session = await _get_session_async(thread_id)
        try:
            draft = await session.draft_workflow((body.name if body else "").strip())
        except DraftFailed as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)
        return JSONResponse(draft.to_dict())


def _failed_turn_routes(router: APIRouter, state: AppState) -> None:
    """One failed turn saved by the person as a file, to start an evaluation task (0052)."""

    async def list_failed_turns(thread_id: str) -> dict[str, Any]:
        """What each failed turn's file would hold, so the person sees it before saving it."""
        return {"turns": failed_turns(state.settings.state_dir, thread_id)}

    async def export_failed_turn(thread_id: str, body: FailedTurnExport) -> Response:
        """The person's press of Save is the consent decision 0052 asks for: one turn, sent to
        their own browser as a file, never anywhere else."""
        line = find_turn(state.settings.state_dir, thread_id, body.started)
        if line is None:
            return JSONResponse({"error": "That turn is no longer recorded"}, status_code=404)
        candidate = eval_candidate(line, asked=body.asked, went_wrong=body.went_wrong)
        stamp = "".join(ch for ch in body.started[:19] if ch.isdigit())
        return Response(
            json.dumps(candidate, ensure_ascii=False, indent=2) + "\n",
            media_type="application/json; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="failed-turn-{stamp}.json"'},
        )

    router.add_api_route(
        "/api/threads/{thread_id}/failed-turns", list_failed_turns, methods=["GET"]
    )
    router.add_api_route(
        "/api/threads/{thread_id}/failed-turns/export",
        export_failed_turn,
        methods=["POST"],
        response_model=None,
    )


def _file_and_context_routes(router: APIRouter, state: AppState) -> None:
    _get_session = state.get_session

    @router.post("/api/threads/{thread_id}/files/open")
    async def open_thread_file(thread_id: str, body: OpenFileRequest) -> JSONResponse:
        resolved = await _thread_file(state, thread_id, body.path, current=body.current)
        if resolved is None:
            return JSONResponse({"error": "File unavailable"}, status_code=404)
        if not body.reveal and resolved.suffix.lower() not in OPENABLE_EXTENSIONS:
            return JSONResponse(
                {"error": f"{resolved.suffix or 'This'} files can't be opened from here"},
                status_code=400,
            )
        try:
            open_in_os(resolved, reveal=body.reveal)
        except FileNotFoundError:
            return JSONResponse(
                {"error": "No app on this machine can open it -- download it instead."},
                status_code=501,
            )
        except OSError as exc:
            return JSONResponse({"error": f"Couldn't open it: {exc}"}, status_code=501)
        return JSONResponse({"opened": body.path})

    @router.get("/api/threads/{thread_id}/files/download")
    async def download_thread_file(
        request: Request, thread_id: str, path: str, current: bool = False
    ) -> Response:
        # Only versioned image previews have a content revision in the URL.
        headers = {"Cache-Control": "no-store"} if "v" not in request.query_params else {}
        resolved = await _thread_file(state, thread_id, path, current=current)
        if resolved is None:
            return JSONResponse({"error": "File unavailable"}, status_code=404, headers=headers)
        return FileResponse(resolved, filename=resolved.name, headers=headers)

    router.add_api_route(
        "/api/threads/{thread_id}/files/download", download_thread_file, methods=["HEAD"]
    )

    @router.get("/api/threads/{thread_id}/context-breakdown")
    async def get_context_breakdown_endpoint(thread_id: str) -> dict[str, Any]:
        # Deliberately reuses _get_session (the same live-session cache
        # every WS-driven call goes through), not a fresh throwaway
        # ChatSessionLG -- the whole point is reporting *this* thread's
        # real, currently-bound tool/skill/MCP set and its actual last
        # usage report, not a generic recomputation from scratch.
        session = await _get_session(thread_id)
        return await session.get_context_breakdown()

    async def set_context_compact(thread_id: str, body: CompactThreshold) -> JSONResponse:
        session = await _get_session(thread_id)
        try:
            if not session.set_compact_percent(body.percent):
                return JSONResponse({"error": "The conversation is busy."}, status_code=409)
        except ValueError:
            return JSONResponse({"error": "Invalid compaction threshold."}, status_code=422)
        except OSError:
            return JSONResponse({"error": "Could not save the threshold."}, status_code=503)
        return JSONResponse(await session.get_context_breakdown())

    router.add_api_route(
        "/api/threads/{thread_id}/context-compact", set_context_compact, methods=["PUT"]
    )


def _subagent_routes(router: APIRouter, state: AppState) -> None:
    settings = state.settings

    # -- Sub Agents panel. Reads are polled; a running session also nudges
    # the tab with "subagents_changed". Stopping is the user's call, so it's
    # a REST action here, not a model tool.

    @router.get("/api/threads/{thread_id}/subagents")
    async def list_subagents_endpoint(thread_id: str) -> list[dict[str, Any]]:
        tasks = SubAgentTaskStore(settings.state_dir).list_for_thread(thread_id)
        return [t.to_dict() for t in tasks]

    @router.get("/api/subagents/{task_id}/transcript")
    async def get_subagent_transcript_endpoint(task_id: str) -> JSONResponse:
        task = SubAgentTaskStore(settings.state_dir).load(task_id)
        if task is None:
            return JSONResponse({"error": f"No sub-agent task {task_id!r}"}, status_code=404)
        transcript = get_subagent_transcript(task_id)
        entries = (transcript or {}).get("entries", [])
        return JSONResponse({"task": task.to_dict(), "entries": entries})

    @router.post("/api/subagents/{task_id}/stop")
    async def stop_subagent_endpoint(task_id: str) -> JSONResponse:
        try:
            return JSONResponse(stop_subagent_task(settings.state_dir, task_id))
        except KeyError as exc:
            return JSONResponse({"error": str(exc)}, status_code=404)
        except ValueError as exc:
            return JSONResponse({"error": str(exc)}, status_code=409)

    @router.delete("/api/threads/{thread_id}/subagents")
    async def forget_finished_subagents_endpoint(thread_id: str) -> dict[str, int]:
        return {"removed": forget_finished_subagents(settings.state_dir, thread_id)}


def _background_task_routes(router: APIRouter, state: AppState) -> None:
    settings = state.settings

    # Background scripts share the panel with sub-agents; the same four
    # actions, over their own store.

    @router.get("/api/threads/{thread_id}/background-tasks")
    async def list_background_tasks_endpoint(thread_id: str) -> list[dict[str, Any]]:
        tasks = BackgroundTaskStore(settings.state_dir).list_for_thread(thread_id)
        return [t.to_dict() for t in tasks]

    @router.get("/api/background-tasks/{task_id}/log")
    async def get_background_task_log_endpoint(task_id: str) -> JSONResponse:
        log = read_background_log(settings.state_dir, task_id)
        if log is None:
            return JSONResponse({"error": f"No background task {task_id!r}"}, status_code=404)
        return JSONResponse(log)

    @router.post("/api/background-tasks/{task_id}/stop")
    async def stop_background_task_endpoint(task_id: str) -> JSONResponse:
        try:
            return JSONResponse(stop_background_task(settings.state_dir, task_id))
        except KeyError as exc:
            return JSONResponse({"error": str(exc)}, status_code=404)
        except ValueError as exc:
            return JSONResponse({"error": str(exc)}, status_code=409)

    @router.delete("/api/threads/{thread_id}/background-tasks")
    async def forget_finished_background_tasks_endpoint(thread_id: str) -> dict[str, int]:
        return {"removed": forget_finished_background_tasks(settings.state_dir, thread_id)}


def router(state: AppState) -> APIRouter:
    router = APIRouter()
    _listing_routes(router, state)
    _search_route(router, state)
    _group_and_lifecycle_routes(router, state)
    _delete_and_rename_routes(router, state)
    _fork_route(router, state)
    _task_and_draft_routes(router, state)
    _failed_turn_routes(router, state)
    _file_and_context_routes(router, state)
    _subagent_routes(router, state)
    _background_task_routes(router, state)
    return router

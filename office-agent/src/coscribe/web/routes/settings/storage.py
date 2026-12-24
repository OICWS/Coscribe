"""Settings › Storage: every place Coscribe writes, its size, and clearing what can be cleared."""

from __future__ import annotations

import asyncio
import json
import os
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from ....conversation import PreviewCleanup, open_in_os, trash_file
from ....runtime_lg import AuditLog, record_decision
from ....state_files import read_text_with_retry
from ....tools import BackgroundTaskStore, ScheduledTriggerStore, running_subagent
from ... import storage as places
from ...state import AppState

_SCRIPT_MAY_RUN = 24 * 60 * 60


class UploadToRecycle(BaseModel):
    path: str
    # As it was listed: a file changed since stays.
    size: int
    modified: int


class UploadsToRecycle(BaseModel):
    files: list[UploadToRecycle]


def _refused(why: str, status: int = 409) -> JSONResponse:
    """`error` is a code: the page words it in the person's language."""
    return JSONResponse({"error": why}, status_code=status)


def _records(folder: Path) -> list[Path]:
    """`glob` finds nothing in a folder it may not read; that must not look like no work."""
    try:
        return [Path(entry) for entry in os.scandir(folder) if entry.name.endswith(".json")]
    except FileNotFoundError:
        return []


def _recycle(file: UploadToRecycle) -> None:
    now = Path(file.path).lstat()
    if (now.st_size, now.st_mtime_ns // 1_000_000) != (file.size, file.modified):
        raise OSError("Changed since it was listed")
    trash_file(Path(file.path))


def _spellings(name: str) -> set[bytes]:
    # A tool's arguments and results can hold a name as JSON escapes it.
    return {name.encode(), json.dumps(name)[1:-1].encode()}


class _Pages:
    def __init__(self, state: AppState) -> None:
        self._state_dir = state.settings.state_dir
        self._storage = places.Storage(state.settings)
        self._checkpointer_holder = state.checkpointer_holder
        self._previews = PreviewCleanup(
            self._state_dir, lambda: state.checkpointer_holder["checkpointer"], state.sessions
        )
        # One clearing at a time: a second press would count what the first one is removing.
        self._clearing = asyncio.Lock()

    async def _refusal(self) -> JSONResponse | None:
        try:
            return _refused("at_work") if await asyncio.to_thread(self._at_work) else None
        except Exception:  # noqa: BLE001 -- a record that can't be read may be of a running one
            return _refused("cannot_tell")

    def _at_work(self) -> bool:
        """Whether anything could be using a run's files: a conversation part way (a scheduled
        run is one too), a background agent, a script or command in the background, or a run
        another process started."""
        agents = _records(self._state_dir / "subagent_tasks")
        # Raises where `list_all` would find no task.
        _records(self._state_dir / "scheduled_tasks")
        runs = [r for t in ScheduledTriggerStore(self._state_dir).list_all() for r in t.runs]
        return (
            any(run.status == "running" for run in runs)
            or any(running_subagent(record.stem) is not None for record in agents)
            or self._script_running()
            or self._previews.turn_running()
        )

    def _script_running(self) -> bool:
        tasks = BackgroundTaskStore(self._state_dir)
        for record in _records(tasks.root):
            try:
                status = json.loads(read_text_with_retry(record)).get("status")
            except FileNotFoundError:
                continue
            except (ValueError, AttributeError):
                status = None  # Damaged: it may be running, for as long as the others may.
            if status not in ("running", None):
                continue
            # Loading a record that no script of this process has marks it as interrupted, and the
            # script may still run after a restart or under another process. After a day without
            # a line from it, the mark is right.
            log = tasks.log_path(record.stem)
            newest = max(p.stat().st_mtime for p in (record, log) if p.exists())
            if time.time() - newest < _SCRIPT_MAY_RUN:
                return True
            task = tasks.load(record.stem) if status else None
            if task is not None and task.status == "running":
                return True
        return False

    def _audit(self, what: str, result: dict[str, Any]) -> None:
        record_decision(
            AuditLog(self._state_dir),
            thread_id="",
            tool_name=f"storage_{what}",
            arguments=result,
            decision="approve",
            reason="human",
        )

    def _listed(self) -> list[dict[str, Any]]:
        found = []
        for place in places.PLACES:
            paths, folder = self._storage.paths(place.id), self._storage.folder(place.id)
            if paths or place.id != "other":
                found.append(
                    {
                        "id": place.id,
                        "group": place.group,
                        "exists": bool(paths),
                        "folder": str(folder) if folder else None,
                    }
                )
        return found

    async def get_storage(self) -> dict[str, Any]:
        return {"places": await asyncio.to_thread(self._listed)}

    async def get_size(self, place_id: str) -> Any:
        return vars(await asyncio.to_thread(self._storage.size, place_id))

    async def open_place(self, place_id: str) -> Any:
        folder = await asyncio.to_thread(self._storage.folder, place_id)
        if folder is None or not folder.is_dir():
            return _refused("no_folder", 404)
        try:
            open_in_os(folder, reveal=False)
        except OSError:
            return _refused("cannot_open", 500)
        return {"opened": str(folder)}

    async def clear_place(self, place_id: str) -> Any:
        if place_id != "previews" and place_id not in places.EMPTIED:
            return _refused("not_clearable", 400)
        async with self._clearing:
            if place_id == "previews":
                done = await self._previews.run()
                if done.kept_all_because:
                    return _refused("at_work" if done.changed else "cannot_tell")
                result = {"freed": done.size, "files": done.files, "left": 0}
            else:
                going = await asyncio.to_thread(self._storage.removable, place_id)
                if refused := await self._refusal():
                    return refused
                result = await asyncio.to_thread(places.remove, going)
            self._audit(f"clear_{place_id}", result)
            return result

    async def _uploads_blocked(self) -> bool:
        # Even a direct recycle request must respect references left in the original database.
        try:
            return bool(await self._checkpointer_holder["checkpointer"].has_unconverted())
        except Exception:  # noqa: BLE001 -- unknown references must keep the uploads
            return True

    async def get_uploads(self) -> Any:
        """The uploaded files, each with the conversations and scheduled tasks that name it."""
        if await self._uploads_blocked():
            return _refused("cannot_tell")
        files = await asyncio.to_thread(places.uploads, self._storage)
        names = {name: _spellings(name) for name in {f["name"] for f in files}}
        try:
            used = await self._conversations_naming(names)
            triggers = await asyncio.to_thread(ScheduledTriggerStore(self._state_dir).list_all)
        except Exception:  # noqa: BLE001 -- whatever could not be read may use any of them
            return _refused("cannot_tell")
        tasks = [(t.name, json.dumps(t.to_dict(private=True)).encode()) for t in triggers]
        for file in files:
            spellings = names[file["name"]]
            file["chats"] = used[file["name"]]
            file["tasks"] = [task for task, data in tasks if any(s in data for s in spellings)]
        return {"files": files}

    async def _conversations_naming(self, names: dict[str, set[bytes]]) -> dict[str, list[str]]:
        used: dict[str, list[str]] = {name: [] for name in names}

        def look(thread_id: str, data: bytes) -> None:
            for name, spellings in names.items():
                if thread_id not in used[name] and any(s in data for s in spellings):
                    used[name].append(thread_id)

        if names:
            async for thread_id, data in self._previews.stored_conversations():
                await asyncio.to_thread(look, thread_id, data)
        return used

    async def recycle_uploads(self, payload: UploadsToRecycle) -> Any:
        async with self._clearing:
            if await self._uploads_blocked():
                return _refused("cannot_tell")
            known = {f["path"] for f in await asyncio.to_thread(places.uploads, self._storage)}
            if refused := await self._refusal():
                return refused
            freed = moved = left = 0
            for file in payload.files:
                try:
                    if file.path not in known:
                        raise OSError("Not an upload")
                    await asyncio.to_thread(_recycle, file)
                except OSError:
                    left += 1
                else:
                    freed, moved = freed + file.size, moved + 1
            result = {"freed": freed, "files": moved, "left": left}
            self._audit("recycle_uploads", result)
            return result


def _known(run: Callable[[str], Any]) -> Callable[[str], Any]:
    async def checked(place_id: str) -> Any:
        if place_id not in {p.id for p in places.PLACES}:
            return _refused("unknown", 404)
        return await run(place_id)

    checked.__name__ = run.__name__
    return checked


def router(state: AppState) -> APIRouter:
    router = APIRouter()
    pages = _Pages(state)
    # Registered by reference rather than decorated, so the dead-code check sees them used.
    for path, run, method in (
        ("/api/storage", pages.get_storage, "GET"),
        ("/api/storage-uploads", pages.get_uploads, "GET"),
        ("/api/storage-uploads/recycle", pages.recycle_uploads, "POST"),
        ("/api/storage/{place_id}/size", _known(pages.get_size), "GET"),
        ("/api/storage/{place_id}/open", _known(pages.open_place), "POST"),
        ("/api/storage/{place_id}/clear", _known(pages.clear_place), "POST"),
    ):
        router.add_api_route(path, run, methods=[method])
    return router

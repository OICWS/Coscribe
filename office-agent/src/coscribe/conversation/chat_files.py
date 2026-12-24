"""The files a conversation brought into being, offered for the Recycle Bin when the conversation
is deleted: what its own tool calls created and what was uploaded into it.

A workspace is the person's own folder, so a file is offered only on evidence: the conversation
recorded creating it as it happened (a write that found a file there is not), the file is still
as the conversation last left it (a change since, the person's or a program's, makes it theirs),
and no other conversation touched it or mentions it."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import quote

from .. import tools
from ..runtime import ToolMetadata
from ..state_files import StateUnreadable, forget_state, read_state, write_state
from ..thread_paths import InvalidThreadId, validate_thread_id
from ..tools import WorkspaceScope
from . import artifact_files
from .activity import summarize_activity
from .artifacts import ArtifactRegistry

if TYPE_CHECKING:
    from .session import ChatSessionLG

logger = logging.getLogger(__name__)

CREATED = "created"
UPLOADED = "uploaded"


def file_key(path: str) -> str:
    return os.path.normcase(os.path.abspath(path))


class MadeFiles:
    """One conversation's record: per file it created or was given, its size and time then."""

    def __init__(self, state_dir: str | Path, thread_id: str) -> None:
        # The name as `thread_file` would make it, with the containment check in the
        # normalized-prefix form that code scanning recognizes.
        validate_thread_id(thread_id)
        root = os.path.normpath(os.path.abspath(state_dir))
        full = os.path.normpath(os.path.join(root, quote(thread_id, safe="") + ".made.json"))
        if not full.startswith(root + os.sep):
            raise InvalidThreadId("Conversation file is outside its state directory")
        self._path = Path(full)

    def entries(self, *, changing: bool = False) -> dict[str, dict[str, Any]]:
        return read_state(self._path, dict, changing=changing)

    def wrote(self, path: Path, created: bool) -> None:
        """After a write: a file it created is recorded, and one it recorded is brought up to
        date; a write over a file that was already there records nothing."""
        known = self._to_change()
        key = file_key(str(path))
        if known is not None and (created or key in known):
            self._record(known, key, path, known.get(key, {}).get("origin", CREATED))

    def moved(self, source: Path, destination: Path) -> None:
        """After a move: the destination holds what the source held, the record's or not."""
        known = self._to_change()
        if known is None:
            return
        entry = known.pop(file_key(str(source)), None)
        replaced = known.pop(file_key(str(destination)), None)
        if isinstance(entry, dict):
            # The size and time stay as recorded: a change made before the move is still not
            # the conversation's.
            known[file_key(str(destination))] = {**entry, "location": str(destination)}
        if entry is not None or replaced is not None:
            self._save(known)

    def uploaded(self, path: Path) -> None:
        known = self._to_change()
        if known is not None:
            self._record(known, file_key(str(path)), path, UPLOADED)

    def _to_change(self) -> dict[str, Any] | None:
        """The record, or None when it can't be read now: the file itself is already written,
        so its tool must not fail, and leaving one file out is better than losing the others."""
        try:
            return self.entries(changing=True)
        except StateUnreadable as error:
            logger.warning("A file is left out of its conversation's record: %s", error)
            return None

    def _record(self, known: dict[str, Any], key: str, path: Path, origin: str) -> None:
        try:
            info = path.stat()
        except OSError:
            return
        known[key] = {
            "location": str(path),
            "origin": origin,
            "mtime_ns": info.st_mtime_ns,
            "size": info.st_size,
        }
        self._save(known)

    def _save(self, known: dict[str, Any]) -> None:
        write_state(self._path, known)

    def unchanged(self) -> list[dict[str, Any]]:
        """The recorded files still exactly as the conversation left them."""
        found = []
        for entry in self.entries().values():
            try:
                info = Path(entry["location"]).stat()
            except (OSError, KeyError, TypeError):
                continue
            if (info.st_mtime_ns, info.st_size) == (entry.get("mtime_ns"), entry.get("size")):
                found.append(entry)
        return found

    def forget(self) -> None:
        forget_state(self._path)


def touched_files(activity: dict[str, Any]) -> set[str]:
    """Every file a conversation created, changed, read or was given."""
    return {
        file_key(f["absolute_path"])
        for kind in ("outputs", "references", "attachments")
        for f in activity.get(kind, [])
    }


async def latest_activity(
    checkpointer: Any, thread_id: str, catalog: dict[str, ToolMetadata], scope: WorkspaceScope
) -> dict[str, Any]:
    state = await checkpointer.aget_tuple({"configurable": {"thread_id": thread_id}})
    messages = list(state.checkpoint["channel_values"].get("messages", [])) if state else []
    return summarize_activity(messages, catalog, scope)


async def named_elsewhere(checkpointer: Any, thread_id: str, names: set[str]) -> set[str]:
    """Which of `names` another conversation's stored messages mention, at any time: a
    conversation compacted since keeps its old messages in the store, not in its history.

    Both tables are read: trimming a chat deletes the writes of the checkpoints it drops, and
    every message they held stays in a checkpoint it keeps."""
    if not names:
        return set()
    # Windows names ignore case, and matching more only keeps more.
    wanted = {name: name.lower().encode("utf-8") for name in names}
    found: set[str] = set()
    cursor = await checkpointer.conn.execute(
        "SELECT value FROM writes WHERE thread_id != ? AND channel = 'messages'"
        " UNION ALL SELECT checkpoint FROM checkpoints WHERE thread_id != ?",
        (thread_id, thread_id),
    )
    async for (value,) in cursor:
        data = bytes(value).lower() if value is not None else b""
        found.update(name for name, raw in wanted.items() if name not in found and raw in data)
        if len(found) == len(wanted):
            break
    return found


def _side(path: Path) -> Path | None:
    if path.suffix.lower() == ".pptx":
        files = tools.deck_files(path)
        return files[1] if len(files) > 1 else None
    if path.suffix.lower() == ".md":
        folder = tools.doc_side_folder(path)
        if folder.is_dir():
            try:
                tools.read_doc_file(path)
            except tools.NotADoc:
                return None
            except ValueError as exc:
                raise OSError("Cannot check the Doc for cleanup") from exc
            return folder
    return None


def _contents(folder: Path) -> list[Path]:
    """Fail closed on links, special files, empty subfolders and unreadable directories."""
    if folder.resolve() != folder:
        raise OSError("A cleanup folder changed")
    files: list[Path] = []
    for path in folder.iterdir():
        if path.resolve() != path:
            raise OSError("A cleanup path changed")
        if path.is_dir():
            files.extend(_contents(path))
        elif path.is_file():
            files.append(path)
        else:
            raise OSError("Unknown cleanup member")
    if not files:
        raise OSError("No ownership record for an empty folder")
    return files


def _standalone(path: Path, scope: WorkspaceScope) -> bool:
    # A rebuild of a pre-existing deck records its new snapshots but not the deck.
    # A marker can veto a standalone move. It never grants ownership of any file.
    relative = Path(scope.relative(path))
    if relative.is_absolute():
        return False
    for folder in path.parents[: len(relative.parts) - 1]:
        if (folder / "build.json").is_file() or (
            folder.suffix.lower() == ".doc" and folder.with_suffix(".md").is_file()
        ):
            return False
    return True


def _whole_groups(known: list[Path], allowed: set[str], scope: WorkspaceScope) -> set[str]:
    """Hide individual members even when their primary file was changed or shared."""
    offered = allowed.intersection(file_key(str(p)) for p in known if _standalone(p, scope))
    for path in known:
        if path.suffix.lower() not in (".md", ".pptx"):
            continue
        folder = _side(path)
        if folder is None:
            continue
        offered.difference_update(file_key(str(p)) for p in known if folder in p.parents)
        try:
            members = _contents(folder)
            if all(
                file_key(str(p)) in allowed and scope.resolve(str(p), delete=True) == p
                for p in members
            ):
                continue
        except OSError:
            pass
        offered.discard(file_key(str(path)))
    return offered


class ChatFiles:
    """A conversation's own files, read for the delete dialog and moved by the delete."""

    def __init__(
        self,
        state_dir: str | Path,
        registry: ArtifactRegistry,
        scope_of: Callable[[str], WorkspaceScope],
        sessions: Mapping[str, ChatSessionLG],
        checkpointer_holder: dict[str, Any],
    ) -> None:
        self._state_dir = state_dir
        self._registry = registry
        self._scope_of = scope_of
        self._sessions = sessions
        self._checkpointer_holder = checkpointer_holder
        # Per conversation, the files it touched as of its newest checkpoint: every delete reads
        # all the others, and most of them have not moved on since the last one.
        self._touched: dict[str, tuple[str, set[str]]] = {}

    @staticmethod
    def record(state_dir: str | Path, thread_id: str) -> MadeFiles | None:
        """The conversation's record, None for an id no record can be kept under."""
        try:
            return MadeFiles(state_dir, thread_id)
        except InvalidThreadId:
            return None

    async def of(self, thread_id: str) -> list[dict[str, Any]]:
        record = self.record(self._state_dir, thread_id)
        if record is None:
            return []
        made = record.unchanged()
        if not made:
            return []
        checkpointer = self._checkpointer_holder["checkpointer"]
        await checkpointer.setup()
        # Which tools write a file is known to the sessions; one of them is enough, and a read
        # must not start one. With none, nothing can be shown to be this conversation's alone.
        session = next(iter(self._sessions.values()), None)
        if session is None:
            return []
        elsewhere = await self._elsewhere(thread_id, session.tool_catalog())
        elsewhere.update(
            file_key(e["location"]) for e in self._registry.entries() if e["thread_id"] != thread_id
        )
        candidates = [e for e in made if file_key(e["location"]) not in elsewhere]
        names = {Path(e["location"]).name for e in candidates}
        named = await named_elsewhere(checkpointer, thread_id, names)
        scope = self._scope_of(thread_id)
        known = [Path(e["location"]) for e in record.entries().values() if e.get("location")]
        allowed = {
            file_key(e["location"]) for e in candidates if Path(e["location"]).name not in named
        }
        try:
            offered = await asyncio.to_thread(_whole_groups, known, allowed, scope)
        except (OSError, ValueError):
            return []
        return [
            {
                "path": scope.relative(Path(e["location"])),
                "absolute_path": e["location"],
                "name": Path(e["location"]).name,
                "origin": e["origin"],
            }
            for e in candidates
            if file_key(e["location"]) in offered
        ]

    async def _elsewhere(self, thread_id: str, catalog: dict[str, Any]) -> set[str]:
        checkpointer = self._checkpointer_holder["checkpointer"]
        cursor = await checkpointer.conn.execute(
            "SELECT thread_id, MAX(checkpoint_id) FROM checkpoints GROUP BY thread_id"
        )
        touched: set[str] = set()
        for other, latest in await cursor.fetchall():
            if other == thread_id:
                continue
            cached = self._touched.get(other)
            if cached is None or cached[0] != latest:
                activity = await latest_activity(
                    checkpointer, other, catalog, self._scope_of(other)
                )
                cached = (latest, touched_files(activity))
                self._touched[other] = cached
            touched |= cached[1]
        return touched

    @staticmethod
    def revision(files: list[dict[str, Any]]) -> str:
        items = []
        for file in files:
            path = Path(file["absolute_path"])
            side = _side(path)
            for member in [path, *(_contents(side) if side else [])]:
                with member.open("rb") as stream:
                    items.append(
                        (str(path), str(member), hashlib.file_digest(stream, "sha256").hexdigest())
                    )
        return hashlib.sha256(json.dumps(sorted(items)).encode()).hexdigest()

    async def trash(self, thread_id: str, revision: str) -> list[str]:
        """Moves the conversation's own files to the Recycle Bin; returns the paths that went. A
        file that can't be moved stays, and the conversation is deleted all the same."""
        listed = await self.of(thread_id)
        return await asyncio.to_thread(self._trash_list, thread_id, listed, revision)

    def _trash_list(self, thread_id: str, listed: list[dict[str, Any]], revision: str) -> list[str]:
        paths = [Path(file["absolute_path"]) for file in listed]
        scope = self._scope_of(thread_id)
        with tools.document_files.reserve_files(*paths, *(p.parent for p in paths)):
            if any(scope.resolve(str(path), delete=True) != path for path in paths):
                raise OSError("A cleanup path changed")
            groups = {p: (folder, _contents(folder)) for p in paths if (folder := _side(p))}
            members = [m for folder, files in groups.values() for m in [folder, *files]]
            with tools.document_files.reserve_files(*members):
                if any(scope.resolve(str(m), delete=True) != m for m in members):
                    raise OSError("A cleanup path changed")
                if self.revision(listed) != revision:
                    raise OSError("The files offered for cleanup changed")
                return self._move_list(thread_id, listed, groups)

    def _move_list(
        self,
        thread_id: str,
        listed: list[dict[str, Any]],
        groups: dict[Path, tuple[Path, list[Path]]],
    ) -> list[str]:
        moved: list[str] = []
        record = self.record(self._state_dir, thread_id)
        for file in listed:
            location = file["absolute_path"]
            # Checked again just before it goes: the person may have saved it while the other
            # conversations were being read.
            path = Path(location)
            unchanged = {Path(e["location"]) for e in record.unchanged()} if record else set()
            if path not in unchanged:
                continue
            try:
                if path in groups:
                    folder, members = groups[path]
                    if not unchanged.issuperset(members) or set(_contents(folder)) != set(members):
                        continue
                    artifact_files.trash_file(path, expected_folder=folder)
                elif _side(path) is None:
                    _trash_one(location)
                else:
                    continue
            except OSError:
                continue
            moved.append(location)
        gone = {file_key(m) for m in moved}
        for root, (_, members) in groups.items():
            if file_key(str(root)) in gone:
                gone.update(file_key(str(m)) for m in members)
        for entry in self._registry.entries():
            if file_key(entry["location"]) in gone:
                self._registry.remove(entry["id"])
        return moved


def _trash_one(location: str) -> None:
    from send2trash import send2trash

    send2trash(location)

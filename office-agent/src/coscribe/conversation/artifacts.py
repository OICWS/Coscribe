"""The decks, documents, designs and dashboards coscribe made, for the Artifacts page: a registry
of them that outlives the conversation that made each one, and each one's kind, name, time and,
for a document, its opening lines.

An artifact is what coscribe made and the app can open and edit, from a source it owns: a Doc, a
deck it built, a design, a dashboard. A Word or Excel file is a file for Word or Excel (decision
0027), and a deck the person brought and coscribe only changed is theirs.

A conversation's Outputs list says what it made (`activity.summarize_activity`); the registry
adopts those files, and from then on an artifact is the file, not the conversation. The files
themselves are read fresh, so a deck edited in the Slides panel shows its new time."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import secrets
import sqlite3
import threading
from datetime import datetime
from pathlib import Path
from typing import Any

from coscribe_dashboard import is_dashboard
from langchain_core.messages import BaseMessage

from .. import chat_cleanup, tools
from ..config import Settings
from ..runtime import Environments, ToolMetadata
from ..runtime_lg import CheckpointConversations
from ..state_files import keep_damaged, read_state, write_state
from ..thread_paths import is_thread_id
from ..tools import NotADoc, WorkspaceScope, read_doc_file
from .activity import summarize_activity
from .artifact_files import recover_trash
from .design_canvas import canvas_name, in_canvas_folder, is_canvas
from .file_moves import FileMoves, move_row
from .folder_access import checked_folder

ARTIFACT_KINDS = {
    ".pptx": "slides",
    # Only a Doc (a Markdown file marked in its front matter) is one; `describe_artifact` checks.
    ".md": "docs",
    # A page marked as a dashboard is one; `describe_artifact` checks.
    ".html": "design",
}
_EXCERPT_CHARS = 280


def _kind(name: str) -> str | None:
    # Word and PowerPoint leave a `~$name` lock file beside a file that is open.
    if name.startswith("~$"):
        return None
    return "design" if is_canvas(name) else ARTIFACT_KINDS.get(Path(name).suffix.lower())


def _made(output: dict[str, Any]) -> bool:
    """A deck is coscribe's only if the conversation created it: one the person brought is theirs
    however it was changed. A Doc or a design also counts when a script or a write tool replaced
    it whole."""
    kind = _kind(output["name"])
    if kind == "slides":
        return bool(output["action"] == "created")
    return kind is not None and bool(output["rewritten"])


def artifact_paths(
    messages: list[BaseMessage],
    catalog: dict[str, ToolMetadata],
    scope: WorkspaceScope,
    moves: FileMoves | None = None,
) -> list[str]:
    """The artifacts the messages made, most recently touched first."""
    outputs = summarize_activity(messages, catalog, scope, moves)["outputs"]
    # The display name of a file in an extra folder can also name a different main-folder file.
    return [
        o["path"] if Path(o["absolute_path"]).is_relative_to(scope.root) else o["absolute_path"]
        for o in outputs
        if o["exists"] and _made(o)
    ]


def artifact_id(location: str) -> str:
    """Preferred ID for a new entry, unless a renamed file still holds it."""
    return hashlib.sha1(os.path.normcase(location).encode("utf-8")).hexdigest()[:16]


def _current_pick(settings: Settings, folder: Path) -> bool:
    """A current workspace pick needs its library grant unless the library cannot hold it."""
    if not folder.is_absolute() or not folder.is_dir():
        return False
    if settings.allowed_access(folder) is not None:
        return True
    # Use the same eligibility check as join_library. Only the current workspace
    # can supply these picks, and reach_of still determines their access level.
    eligible, _ = checked_folder(str(folder))
    return eligible is None


def _unique_entry(entries: list[dict[str, Any]], artifact: str) -> dict[str, Any] | None:
    matches = [entry for entry in entries if entry["id"] == artifact]
    if len(matches) > 1:
        logging.getLogger(__name__).warning("Ambiguous artifact ID %s left unchanged", artifact)
        return None
    return matches[0] if matches else None


def _move_entry(
    entries: list[dict[str, Any]], source: Path, artifact: str | None
) -> dict[str, Any] | None:
    matches = [e for e in entries if Path(e["location"]) == source]
    if not matches and artifact is None:
        return None
    if len(matches) != 1 or _unique_entry(entries, artifact or matches[0]["id"]) is not matches[0]:
        raise OSError("The artifact binding changed")
    return matches[0]


_trash_checked: set[Path] = set()
_trash_checked_lock = threading.Lock()


class ArtifactRegistry:
    """The artifacts coscribe made: one JSON file under the state dir, each entry the file's
    location and primary folder, bound to the creating chat or its workspace after deletion."""

    # The menu and agent each have their own instance. A move now updates the registry
    # from a worker thread while the event loop may be adopting a new artifact.
    _lock = threading.Lock()

    def __init__(self, state_dir: str | Path) -> None:
        self._path = Path(state_dir) / "artifacts.json"
        self.moves = FileMoves(state_dir)
        try:
            tools.document_files.recover_doc_rename(self._path.parent, self._registered_path)
        except OSError as error:
            # Keep the evidence and fence another rename without blocking unrelated chats.
            logging.getLogger(__name__).warning("%s", error)
        self._recover_trash()

    def _recover_trash(self) -> None:
        # Only a stopped process leaves a group half recycled, so once per process is enough.
        state = self._path.parent.resolve()
        with _trash_checked_lock:
            if state in _trash_checked:
                return
            _trash_checked.add(state)
        places = {e.get("location") for e in self.entries()}
        for folder in sorted({Path(p).parent for p in places if isinstance(p, str)}):
            try:
                recover_trash(folder)
            except OSError as error:
                logging.getLogger(__name__).warning("Cannot finish a delete: %s", error)

    def _registered_path(self, artifact: str) -> Path | None:
        entry = _unique_entry(self.entries(strict=True), artifact)
        return Path(entry["location"]) if entry else None

    def mover(self, artifact: str | None = None) -> tools.document_files.RegisteredMove:
        def identity(source: Path) -> str | None:
            rows = self.entries(strict=True)
            entry = _move_entry(rows, source, artifact)
            return str(entry["id"]) if entry else None

        return tools.document_files.RegisteredMove(
            self._path.parent,
            identity,
            lambda source, target: self.moved(source, target, artifact=artifact),
        )

    def entries(self, *, strict: bool = False, changing: bool = False) -> list[dict[str, Any]]:
        if changing:
            data = read_state(self._path, list, changing=True)
            rows = [e for e in data if isinstance(e, dict) and "id" in e]
            if rows != data:
                keep_damaged(self._path)
            return rows
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return []
        except (OSError, ValueError) as error:
            if strict:
                raise OSError("Cannot verify the artifact registry") from error
            return []
        rows = (
            [e for e in data if isinstance(e, dict) and "id" in e] if isinstance(data, list) else []
        )
        if strict and (rows != data or any(not isinstance(e.get("location"), str) for e in rows)):
            raise OSError("Cannot verify the artifact registry")
        return rows

    def get(self, artifact: str) -> dict[str, Any] | None:
        return _unique_entry(self.entries(), artifact)

    def _save(self, entries: list[dict[str, Any]]) -> None:
        write_state(self._path, entries)

    def producer(self, thread_id: str) -> dict[str, str] | None:
        """A chat ID can be reused. Its message log identifies this particular conversation."""
        state = self._path.parent
        generation = CheckpointConversations.chat_generation(state, thread_id)
        if generation is None:
            return None
        return {
            "generation": generation,
            "workspace": Environments(state).environment_of(thread_id),
        }

    @staticmethod
    def _digest(row: dict[str, Any]) -> str:
        return hashlib.sha256(json.dumps(row, sort_keys=True, allow_nan=False).encode()).hexdigest()

    def receipt(self, chat: str) -> chat_cleanup.Receipt:
        owner = self.producer(chat)
        if not owner:
            raise OSError("Missing conversation generation")
        with self._lock:
            rows = {
                row["id"]: self._digest(row)
                for row in self.entries(changing=True)
                if row.get("thread_id") == chat and row.get("owner") == owner
            }
        return chat_cleanup.Receipt(chat, owner["generation"], owner["workspace"], json.dumps(rows))

    def complete_retention(self, settings: Settings, receipt: chat_cleanup.Receipt) -> None:
        expected = receipt.digests()
        if not expected:
            return
        with self._lock:
            rows = self.entries(changing=True)
            owner = {"generation": receipt.generation, "workspace": receipt.workspace}
            retained = {"retained": receipt.workspace}
            changed = False
            pending = False
            for key, digest in expected.items():
                row = _unique_entry(rows, key)
                if row is None or not digest:
                    pending = True
                    continue
                try:
                    verified = (
                        row.get("thread_id") == receipt.chat
                        and row.get("owner") in (owner, retained)
                        and self._digest(dict(row, owner=owner)) == digest
                        and self.current(settings, dict(row, owner=retained)) is not None
                    )
                except (OSError, sqlite3.Error, ValueError, TypeError, KeyError, RuntimeError):
                    verified = False
                if not verified:
                    pending = True
                    continue
                if row["owner"] != retained:
                    row["owner"] = retained
                    changed = True
            if changed:
                self._save(rows)
            if pending:
                raise OSError("Registration needs verification")

    @staticmethod
    def current(
        settings: Settings, entry: dict[str, Any], *, write: bool = False, delete: bool = False
    ) -> tuple[WorkspaceScope, dict[str, Any]] | None:
        """Verify the producer before inspecting the file. Its saved root only narrows access."""
        owner = entry.get("owner")
        thread = entry.get("thread_id")
        if not isinstance(owner, dict) or not isinstance(thread, str) or not is_thread_id(thread):
            return None
        if not isinstance(entry.get("id"), str) or not entry["id"]:
            return None
        state = settings.state_dir
        environments = Environments(state)
        if set(owner) == {"retained"} and isinstance(owner["retained"], str):
            workspace = environments.get(owner["retained"])
        elif set(owner) == {"generation", "workspace"}:
            workspace = environments.for_thread(thread)
            generation = CheckpointConversations.chat_generation(state, thread)
            if not generation or owner != {"generation": generation, "workspace": workspace["id"]}:
                return None
        else:
            return None
        if workspace is None or not isinstance(entry.get("location"), str):
            return None
        try:
            folders = [Path(f) for f in workspace["folders"]]
            root, *others = folders or [settings.workspace_root]
            if entry.get("folders") != [str(root)] or not root.is_dir():
                return None
            # No previous picks or chat-only permissions travel with a retained artifact.
            selected = [f for f in others if _current_pick(settings, f)]
            read, writable, deletable = settings.reach_of(selected)
            scope = WorkspaceScope(
                root,
                extra_readable=read,
                extra_writable=writable,
                extra_deletable=deletable,
                create_root=False,
            )
            location = entry["location"]
            if scope.resolve(location, write=write, delete=delete) != Path(location):
                return None
        except (OSError, ValueError, RuntimeError):
            return None
        return scope, workspace

    def adopt(
        self,
        locations: list[str],
        folders: list[str],
        thread_id: str,
        *,
        owner: dict[str, str] | None = None,
    ) -> None:
        with self._lock:
            self._adopt(locations, folders, thread_id, owner)

    def _adopt(
        self,
        locations: list[str],
        folders: list[str],
        thread_id: str,
        owner: dict[str, str] | None = None,
    ) -> None:
        known = self.entries(changing=True)
        have = {os.path.normcase(e["location"]) for e in known}
        # A deleted artifact's renames stay on record under its ID, so a new file never gets it.
        used = {e["id"] for e in known} | {m["id"] for m in self.moves.rows()}
        added = []
        for location in locations:
            key = os.path.normcase(location)
            if key in have:
                continue
            have.add(key)
            identity = artifact_id(location)
            while identity in used:
                identity = secrets.token_hex(8)
            used.add(identity)
            added.append(
                {
                    "id": identity,
                    "location": location,
                    "folders": folders[:1],
                    "owner": owner,
                    "thread_id": thread_id,
                    "created_at": datetime.now().isoformat(),
                }
            )
        if added:
            self._save([*known, *added])

    def update(self, artifact: str, **fields: Any) -> None:
        """Changes an entry's fields, the id being the one thing that stays."""
        with self._lock:
            entries = self.entries(changing=True)
            entry = _unique_entry(entries, artifact)
            if entry is not None:
                entry.update(fields)
                self._save(entries)

    def moved(self, source: Path, target: Path, *, artifact: str | None = None) -> None:
        """Commit the binding last, while the file move can still roll back."""
        with self._lock:
            entries = self.entries(strict=True)
            if source != target and any(Path(e["location"]) == target for e in entries):
                raise OSError("Another artifact is registered at this destination")
            entry = _move_entry(entries, source, artifact)
            if entry is None:
                return
            entry["location"] = str(target)
            if source == target:
                self._save(entries)
                return
            # First: the registry's new location is what commits it (`FileMoves.rows`), so a
            # stop in between leaves neither a rename without its record nor the reverse.
            before = self.moves.rows(strict=True)
            self.moves.replace([*before, move_row(entry["id"], source, target)])
            try:
                self._save(entries)
            except OSError:
                self.moves.replace(before)
                raise

    def remove(self, artifact: str) -> None:
        with self._lock:
            entries = self.entries(changing=True)
            entry = _unique_entry(entries, artifact)
            if entry is not None:
                entries.remove(entry)
                self._save(entries)


async def adopt_thread(
    registry: ArtifactRegistry,
    checkpointer: Any,
    thread_id: str,
    catalog: dict[str, ToolMetadata],
    scope: WorkspaceScope,
    folders: list[str],
) -> None:
    """Register what the conversation created, read from its checkpoint."""
    owner = registry.producer(thread_id)
    if owner is None:
        return
    state = await checkpointer.aget_tuple({"configurable": {"thread_id": thread_id}})
    messages = list(state.checkpoint["channel_values"].get("messages", [])) if state else []
    paths = await asyncio.to_thread(artifact_paths, messages, catalog, scope, registry.moves)
    if owner != registry.producer(thread_id):
        return
    # Existing registrations go through the same check on list and open. A repeated
    # output path never rebinds a legacy row or inspects its contents during adoption.
    known = {
        row.get("location") for row in registry.entries() if isinstance(row.get("location"), str)
    }
    found = []
    for path in paths:
        try:
            location = str(scope.resolve(path))
        except (OSError, ValueError, RuntimeError):
            continue
        if location not in known and describe_artifact(scope, location):
            found.append(location)
    if found:
        registry.adopt(found, folders, thread_id, owner=owner)


def describe_artifact(scope: WorkspaceScope, path: str) -> dict[str, Any] | None:
    """The artifact at `path` as it is on disk now, None when it is gone or not one."""
    kind = _kind(Path(path).name)
    if kind is None:
        return None
    try:
        resolved = scope.resolve(path)
    except (PermissionError, OSError, ValueError):
        return None
    if not resolved.is_file() or (kind == "design" and in_canvas_folder(resolved)):
        return None
    stat = resolved.stat()
    page = kind == "design" and not is_canvas(resolved)
    if page and _is_dashboard(str(resolved), stat.st_mtime_ns):
        kind = "dashboard"
    excerpt = _excerpt(str(resolved), stat.st_mtime_ns) if kind == "docs" else None
    if resolved.suffix.lower() == ".md" and excerpt is None:
        return None
    return {
        "path": scope.relative(resolved),
        "location": str(resolved),
        "name": canvas_name(resolved) if is_canvas(resolved) else resolved.stem,
        "kind": kind,
        "modified_at": datetime.fromtimestamp(stat.st_mtime).isoformat(),
        "excerpt": excerpt,
    }


# A page's kind by file and version, as the excerpts below.
_dashboards: dict[tuple[str, int], bool] = {}


def _is_dashboard(location: str, modified_ns: int) -> bool:
    key = (location, modified_ns)
    if key not in _dashboards:
        if len(_dashboards) >= 256:
            _dashboards.clear()
        try:
            with open(location, "rb") as page:
                _dashboards[key] = is_dashboard(page.read(8192))
        except OSError:
            _dashboards[key] = False
    return _dashboards[key]


# A document's excerpt by file and version; the whole table goes when it grows large.
_excerpts: dict[tuple[str, int], dict[str, str] | None] = {}


def _excerpt(location: str, modified_ns: int) -> dict[str, str] | None:
    key = (location, modified_ns)
    if key not in _excerpts:
        if len(_excerpts) >= 256:
            _excerpts.clear()
        _excerpts[key] = _read_excerpt(location)
    return _excerpts[key]


def _read_excerpt(location: str) -> dict[str, str] | None:
    """A Doc's title and its first lines of text; None for a Markdown file that is not a Doc."""
    try:
        read = read_doc_file(Path(location))
    except (NotADoc, OSError, ValueError):
        return None
    text = " ".join(b["text"] for b in read["blocks"] if b["kind"] == "paragraph")
    return {"heading": str(read["title"])[:120], "text": text[:_EXCERPT_CHARS]}

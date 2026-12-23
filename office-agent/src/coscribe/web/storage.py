"""Every place Coscribe writes, for Settings › Storage: what it is, how large it is and whether
the person can clear it here.

`PLACES` is the one list. A name in the state folder that no place claims is shown under
`other`, and `tests/test_storage_places.py` fails when code writes one. Only folders listed here
are read, a link is never followed, and no file's content is shown."""

from __future__ import annotations

import os
import shutil
import stat
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from fnmatch import fnmatch
from pathlib import Path
from typing import Any, Literal

from ..config import Settings
from ..runtime import Environments, app_data_dir, dotenv_path
from ..state_files import read_state
from ..tools import doc_side_folder

Group = Literal["clear", "reinstall", "elsewhere", "shown", "yours"]


@dataclass(frozen=True)
class Place:
    id: str
    group: Group
    # Names in the state folder, as patterns. The first place with a match has the file.
    state: tuple[str, ...] = ()
    # The same in the desktop app's data folder, which holds the state folder.
    app: tuple[str, ...] = ()


PLACES: tuple[Place, ...] = (
    Place("previews", "clear", ("previews",)),
    Place("script_output", "clear", ("script-output",)),
    Place(
        "scratch",
        "clear",
        ("script-scratch", "script-edits", "script-inputs", "foreign-decks", "isolation-test-*"),
    ),
    Place("old_logs", "clear", ("turns.1.jsonl",), ("logs/*.old",)),
    Place(
        "python_packages",
        "reinstall",
        ("script-env", "script-env.initializing", "python", "script_env_interpreter.txt"),
    ),
    Place("node_packages", "reinstall", ("node-env",)),
    Place("libreoffice", "reinstall", ("libreoffice",)),
    Place("code", "reinstall", ("codex",)),
    Place(
        "chats",
        "elsewhere",
        (
            "*.title",
            "*.meta.json",
            "*.model.json",
            "*.tasks.json",
            "*.inbox.json",
            "*.made.json",
            "*.workspace",
            "*.save-offered",
            "*.cell-drafts.sqlite3*",
            "*.doc-drafts.sqlite3*",
            "artifact-moves.json",
            "artifacts.json",
            "background_tasks",
            "connector_offers.json",
            "design_edits",
            "design_undo",
            "doc-rename.json",
            "doc_edits",
            "effects.sqlite*",
            "folder-briefs.json",
            "script-commits",
            "selfwake_seq.json",
            "signals",
            "subagent_tasks",
            "wakes",
        ),
    ),
    Place(
        "scheduled",
        "elsewhere",
        ("scheduled_tasks", "task_memory", "task_versions", "workflow_agents"),
    ),
    Place("design_systems", "elsewhere", ("design_systems",)),
    Place("skills", "elsewhere", ("skills.json", "plugin_sources.json")),
    Place("templates", "elsewhere"),
    Place("browser_data", "elsewhere", (), ("Partitions", "electron")),
    # `chats` is where #1922 puts a file for each conversation.
    Place("chat_database", "shown", ("runtime_lg_checkpoints.sqlite*", "chats")),
    Place("web_pictures", "shown", ("screenshots",)),
    Place("keys", "shown", ("mcp_oauth", "secrets.json*")),
    Place(
        "permissions",
        "shown",
        (
            "capabilities.json",
            "code_permissions.json",
            "connector_permissions.json",
            "connector_tools_seen.json",
            "folder-grants.json",
            "workspace-trust.json",
        ),
    ),
    Place(
        "settings",
        "shown",
        (
            "environments.json",
            "isolation-self-test.json",
            "preview-cleanup.json",
            "unisolated-conversations.json",
        ),
    ),
    Place("command_sandbox", "shown", ("command-sandbox", "command-sandbox.json")),
    Place("audit", "shown", ("audit.jsonl",)),
    Place("logs", "shown", ("turns.jsonl",), ("logs",)),
    Place("uploads", "yours"),
    Place("docs", "yours"),
    Place("other", "shown"),
)
_BY_ID = {place.id: place for place in PLACES}
# Cleared here by removing what is in them. The previews have a clean-up of their own.
EMPTIED = frozenset({"script_output", "scratch", "old_logs"})


def place_of(name: str) -> str:
    """The place a name in the state folder belongs to."""
    return next((p.id for p in PLACES if any(fnmatch(name, pat) for pat in p.state)), "other")


def is_link(path: Path) -> bool:
    info = path.lstat()
    mount_point = getattr(stat, "IO_REPARSE_TAG_MOUNT_POINT", None)
    return stat.S_ISLNK(info.st_mode) or (
        mount_point is not None and getattr(info, "st_reparse_tag", 0) == mount_point
    )


@dataclass
class Size:
    size: int = 0
    files: int = 0
    # A folder that could not be read: the size is what the rest takes.
    unreadable: bool = False
    # A folder of Coscribe's that is a link to somewhere else, which is not counted.
    linked: bool = False


class Storage:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._state = settings.state_dir.resolve()
        app = app_data_dir().resolve()
        # Run from a project folder, Coscribe keeps nothing but its keys in the app's folder.
        self._app = app if app in self._state.parents else None

    def paths(self, place_id: str) -> list[Path]:
        """What is on disk for a place, its folders and files."""
        if place_id == "uploads":
            return [p for p in self.upload_folders() if _exists(p)]
        if place_id == "docs":
            return self._doc_folders()
        if place_id == "other":
            return self._unclaimed()
        place = _BY_ID[place_id]
        named = [p for p in _children(self._state) if place_of(p.name) == place_id]
        if self._app is not None:
            for pattern in place.app:
                named.extend(sorted(self._app.glob(pattern)))
        named.extend(p for p in self._configured().get(place_id, []) if _exists(p))
        return list(dict.fromkeys(named))

    def folder(self, place_id: str) -> Path | None:
        """The one folder to name and open for a place; None when it is spread over several."""
        paths = self.paths(place_id)
        if len(paths) == 1 and paths[0].is_dir():
            return paths[0]
        parents = {p.parent for p in paths}
        return parents.pop() if len(parents) == 1 and place_id not in ("uploads", "docs") else None

    def size(self, place_id: str) -> Size:
        total = Size()
        # A place can hold a part that another one claims, such as the old logs in `logs`.
        others = {q for p in PLACES if p.id != place_id for q in self._parts(p)}
        for path in self.paths(place_id):
            _measure(path, others, total)
        return total

    def _parts(self, place: Place) -> Iterator[Path]:
        if self._app is not None:
            for pattern in place.app:
                if "/" in pattern:
                    yield from self._app.glob(pattern)

    def upload_folders(self) -> list[Path]:
        """`.coscribe/uploads` of every folder a workspace uses."""
        roots = [self._settings.workspace_root]
        for workspace in Environments(self._state).all():
            roots.extend(Path(folder) for folder in workspace["folders"])
        found = (root.resolve() / ".coscribe" / "uploads" for root in roots)
        return list(dict.fromkeys(found))

    def _doc_folders(self) -> list[Path]:
        # The Docs Coscribe knows, read as they are: opening the registry can change files.
        found = []
        for entry in read_state(self._state / "artifacts.json", list):
            location = entry.get("location") if isinstance(entry, dict) else None
            if isinstance(location, str) and location.lower().endswith(".md"):
                folder = doc_side_folder(Path(location))
                if folder.is_dir():
                    found.append(folder)
        return list(dict.fromkeys(found))

    def _configured(self) -> dict[str, list[Path]]:
        """What a setting places, inside the app's folders or elsewhere."""
        s = self._settings
        optional: dict[str, list[Path | None]] = {
            "keys": [dotenv_path(), s.providers_config_path, s.mcp_config_path],
            "settings": [s.memory_path, s.hooks_config_path, s.exec_policy_path],
            "skills": [s.skills_dir],
            "templates": [s.custom_templates_dir],
        }
        return {k: [p.resolve() for p in v if p is not None] for k, v in optional.items()}

    def _unclaimed(self) -> list[Path]:
        loose = [p for p in _children(self._state) if place_of(p.name) == "other"]
        if self._app is not None:
            known = {
                self._state,
                self._settings.workspace_root.resolve(),
                *(p for paths in self._configured().values() for p in paths),
            }
            patterns = [pattern.split("/")[0] for place in PLACES for pattern in place.app]
            loose.extend(
                p
                for p in _children(self._app)
                if p not in known
                and not any(p in k.parents for k in known)
                and not any(fnmatch(p.name, pattern) for pattern in patterns)
            )
        return loose

    def removable(self, place_id: str) -> list[Path]:
        """What clearing a place would remove, taken before asking whether anything is at work:
        a run that starts later makes files that are not in it."""
        if place_id not in EMPTIED:
            raise KeyError(place_id)
        found: list[Path] = []
        for path in self.paths(place_id):
            if not _exists(path) or is_link(path):
                continue
            # The folder itself stays: a script's isolation is granted on it.
            found.extend(_children(path) if path.is_dir() else [path])
        return [p for p in found if _exists(p) and not is_link(p)]


def remove(paths: Iterable[Path]) -> dict[str, int]:
    """What went and what is left, in use by another program."""
    before, after = Size(), Size()
    for path in paths:
        _measure(path, set(), before)
        try:
            if path.is_dir():
                shutil.rmtree(path, ignore_errors=True)
            else:
                path.unlink(missing_ok=True)
        except OSError:
            pass
        _measure(path, set(), after)
    return {"freed": before.size - after.size, "files": before.files - after.files,
            "left": after.files}  # fmt: skip


def uploads(storage: Storage) -> list[dict[str, Any]]:
    """Every uploaded file of the known workspaces, newest first."""
    found = []
    for folder in storage.upload_folders():
        workspace = folder.parent.parent
        # `.coscribe` itself could be a link; what it points to is not ours to offer.
        if folder.resolve() != folder or not folder.is_dir():
            continue
        for path in _files(folder):
            info = path.stat()
            found.append({
                "path": str(path),
                "name": path.name,
                "workspace": str(workspace),
                "size": info.st_size,
                "modified": info.st_mtime_ns // 1_000_000,
            })  # fmt: skip
    return sorted(found, key=lambda f: (-f["modified"], f["path"]))


def _files(folder: Path) -> Iterator[Path]:
    for path in _children(folder):
        if is_link(path):
            continue
        if path.is_dir():
            yield from _files(path)
        elif path.is_file():
            yield path


def _exists(path: Path) -> bool:
    return os.path.lexists(path)


def _children(folder: Path) -> list[Path]:
    try:
        return sorted(folder.iterdir())
    except OSError:
        return []


def _measure(path: Path, skip: set[Path], total: Size) -> None:
    try:
        if is_link(path):
            total.linked = True
            return
        if not path.is_dir():
            total.size += path.stat().st_size
            total.files += 1
            return
    except FileNotFoundError:
        return
    except OSError:
        total.unreadable = True
        return
    folders = [path]
    while folders:
        folder = folders.pop()
        try:
            entries = list(os.scandir(folder))
        except FileNotFoundError:
            continue
        except OSError:
            total.unreadable = True
            continue
        for entry in entries:
            inner = Path(entry.path)
            if inner in skip:
                continue
            try:
                if entry.is_dir(follow_symlinks=False):
                    if not is_link(inner):
                        folders.append(inner)
                elif not entry.is_symlink():
                    total.size += entry.stat(follow_symlinks=False).st_size
                    total.files += 1
            except FileNotFoundError:
                continue
            except OSError:
                total.unreadable = True

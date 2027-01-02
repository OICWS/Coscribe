"""Shared workspace-root path scoping, used by any toolkit that reads or
writes files under a confined root (files, documents, ...).

Beyond the single primary root, optionally accepts extra directories the
user has explicitly trusted -- readable-only or readable+writable -- so a
file that lands outside the workspace (e.g. a browser download folder) can
be read/edited in place instead of needing to be copied into the workspace
first. Writable implies readable. Unconfigured (the default), behavior is
identical to before this existed: everything is confined to `root`.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Callable, Iterator, Sequence
from contextlib import ExitStack, contextmanager
from contextvars import Context, ContextVar
from copy import copy
from pathlib import Path, PureWindowsPath

from .. import private_history
from ..browser_viewport import TEST_VIEWPORT
from ..needs_permission import NeedsPermission
from ..runtime import current_agent
from ._revisions import checks_for_turn

_OFFICE_LOCK_REFUSAL = (
    "{path} is a lock file that Word, Excel or PowerPoint keeps while a document is open; it "
    "goes away when the program closes the document. Don't delete, move or replace it. If a "
    "file can't be changed because it is open, ask the user to close it and tell you when to "
    "continue."
)


def _check_path_parts(path: str | Path) -> None:
    # A Windows component made of dots and spaces need not identify the same
    # directory after normalization. pathlib drops "." and keeps ".." for resolve().
    if os.name == "nt" and any(
        part != ".." and not part.strip(" .") for part in PureWindowsPath(path).parts
    ):
        raise PermissionError(
            "Choose a Windows file or folder name containing more than dots and spaces."
        )


def _scope_folder(value: str | Path) -> Path:
    folder = Path(value).expanduser()
    _check_path_parts(folder)
    resolved = folder.resolve()
    _check_path_parts(resolved)
    return resolved


def _is_office_lock_file(path: str) -> bool:
    # A trailing separator or `.` still names the same file.
    parts = [part for part in re.split(r"[\\/]", path) if part not in ("", ".")]
    return bool(parts) and parts[-1].startswith("~$")


def _office_lock_file_inside(folder: Path) -> Path | None:
    # A rename can succeed even when listing a subfolder fails. Skipping it could move a lock.
    def unreadable(error: OSError) -> None:
        raise PermissionError(
            f"Cannot check for Office lock files in {folder.name}. "
            "Ask the user to check that every subfolder is readable before moving it."
        ) from error

    for current, _dirs, files in os.walk(folder, onerror=unreadable):
        for name in files:
            if name.startswith("~$"):
                return Path(current) / name
    return None


def _without_office_lock_file(resolved: Path, delete: bool) -> Path:
    # Looked for only once the folder is known to be allowed, so a refusal never names a file
    # in a folder the model may not read.
    if delete and resolved.is_dir() and (lock := _office_lock_file_inside(resolved)):
        raise PermissionError(
            _OFFICE_LOCK_REFUSAL.format(path=lock.relative_to(resolved.parent).as_posix())
        )
    return resolved


_Access = Callable[[Path], str | None]
_TURN_FOLDERS: ContextVar[tuple[set[Path], list[Path], _Access | None] | None] = ContextVar(
    "turn_folders", default=None
)
_PreviewOwner = tuple[str, Callable[[], "WorkspaceScope | None"]]
_PREVIEW_OWNER: ContextVar[_PreviewOwner | None] = ContextVar("preview_owner", default=None)
# (path as given, the file or folder it leads to) -> raises when a rule holds it back from reading.
_ReadCheck = Callable[[str, Path], None]
_READ_CHECK: ContextVar[_ReadCheck | None] = ContextVar("read_check", default=None)
# The files the running call has made, which it may open again to check them.
_MADE: ContextVar[set[Path] | None] = ContextVar("made", default=None)
_TURN_SCRATCH: ContextVar[tuple[ExitStack, dict[Path, tuple[Path, str]]] | None] = ContextVar(
    "turn_scratch", default=None
)


def _still_allowed(
    folder: Path, *, write: bool = False, delete: bool = False, current: _Access | None = None
) -> bool:
    """A live check can only remove access from a tool's original lists."""

    def permits(access: str | None) -> bool:
        if delete:
            return access == "read-write-delete"
        if write:
            return access in ("read-write", "read-write-delete")
        return access is not None

    if current and not permits(current(folder)):
        return False
    tracked = _TURN_FOLDERS.get()
    if not tracked or folder not in tracked[0]:
        return True
    _, live, access = tracked
    if access:
        return permits(access(folder))
    return any(_scope_folder(path) == folder for path in live)


class HeldByRule(PermissionError):
    """The workspace's rules on reading (decision 0106) keep a tool from this file."""


class WorkspaceScope:
    HeldByRule = HeldByRule

    @staticmethod
    @contextmanager
    def reading_under(check: _ReadCheck) -> Iterator[None]:
        """Every scope made inside keeps `check` for good: the tools a model calls are built here.
        A scope the app makes for the person's own clicks has none."""
        token = _READ_CHECK.set(check)
        try:
            yield
        finally:
            _READ_CHECK.reset(token)

    @staticmethod
    @contextmanager
    def making() -> Iterator[None]:
        """One call of a tool that writes a file and then looks at what it wrote."""
        token = _MADE.set(set())
        try:
            yield
        finally:
            _MADE.reset(token)

    @staticmethod
    def allowed_extra_folders(folders: Sequence[Path], *, write: bool = False) -> list[Path]:
        """Only narrow a tool's cached grants when launching a new script."""
        return [folder for folder in folders if _still_allowed(_scope_folder(folder), write=write)]

    @staticmethod
    def inherit_extra_folders(child: Context) -> None:
        """Share only the live revocation tracker with a delegated tool context."""
        if (tracked := _TURN_FOLDERS.get()) is not None:
            child.run(_TURN_FOLDERS.set, tracked)
            child.run(_PREVIEW_OWNER.set, _PREVIEW_OWNER.get())

    @staticmethod
    def preview_name(path: str) -> bool:
        return re.fullmatch(r"[0-9a-f]{32}\.png", path) is not None

    @staticmethod
    def preview_owner() -> _PreviewOwner | None:
        return _PREVIEW_OWNER.get()

    @staticmethod
    @contextmanager
    def workflow_previews(
        thread: str, started: str, current: Callable[[], WorkspaceScope | None] | None
    ) -> Iterator[None]:
        """A resumed pass keeps its recorded run identity and rechecks its grants."""

        def preview_scope() -> WorkspaceScope | None:
            if not current or not isinstance(started, str) or not started.strip():
                return None
            scope = current()
            if scope is None or not (generation := scope.preview_generation):
                return None
            if generation(thread) != started:
                return None
            # Recheck the same generation when binding the resulting handle.
            bound = copy(scope)
            bound.preview_generation = lambda owner: (
                started if owner == thread and generation(thread) == started else None
            )
            return bound

        token = _PREVIEW_OWNER.set((thread, preview_scope))
        try:
            with WorkspaceScope.without_scratch():
                yield
        finally:
            _PREVIEW_OWNER.reset(token)

    @staticmethod
    def workflow_context(thread_id: str | None = None) -> Context:
        """Keep only this thread's preview owner and test layout in a fresh agent graph."""
        child = Context()
        owner = _PREVIEW_OWNER.get()
        thread = thread_id if thread_id is not None else (owner[0] if owner else "")

        def current() -> WorkspaceScope | None:
            if not owner or owner[0] != thread:
                return None
            scope = owner[1]()
            if (
                scope is None
                or not scope.preview_generation
                or not scope.preview_generation(thread)
            ):
                return None
            return scope

        # Even a missing owner must go through the check before a renderer starts.
        child.run(_PREVIEW_OWNER.set, (thread, current))
        viewport = TEST_VIEWPORT.get()
        if viewport is not None and viewport.thread_id == thread:
            child.run(TEST_VIEWPORT.set, viewport)
        return child

    @staticmethod
    @contextmanager
    def without_scratch() -> Iterator[None]:
        """A summary or a workflow must not inherit the active script turn."""
        token = _TURN_SCRATCH.set(None)
        try:
            yield
        finally:
            _TURN_SCRATCH.reset(token)

    @staticmethod
    def check_preview_source(source: Path) -> None:
        """Check the original before making or rendering a temporary copy."""
        private_history.check(source)
        if owner := WorkspaceScope.preview_owner():
            scope = owner[1]()
            if scope is None or scope.resolve(str(source)) != source:
                raise PermissionError

    @staticmethod
    def grant_extra_folder(folders: list[Path], folder: Path) -> None:
        """Extend the live list and its revocation history together."""
        tracked = _TURN_FOLDERS.get()
        if tracked and tracked[1] is folders:
            tracked[0].add(_scope_folder(folder))
        folders.append(folder)

    @staticmethod
    @contextmanager
    def track_extra_folders(
        folders: list[Path],
        access: _Access | None = None,
        *,
        thread_folders: Sequence[Path] = (),
        preview_owner: _PreviewOwner | None = None,
    ) -> Iterator[None]:
        """Already-built tools can lose grants during a turn. A later switch replaces
        the list, so it cannot redirect a task which is still running in this context.
        Only a single turn's tool workers can share previous checks."""
        original = {_scope_folder(f) for f in (*folders, *thread_folders)}
        token = _TURN_FOLDERS.set((original, folders, access))
        owner = _PREVIEW_OWNER.set(preview_owner)
        with checks_for_turn(), ExitStack() as cleanup:
            owners: dict[Path, tuple[Path, str]] = {}
            scratch = _TURN_SCRATCH.set((cleanup, owners))
            try:
                yield
            finally:
                owners.clear()  # A copied worker context can outlive the turn.
                _TURN_SCRATCH.reset(scratch)
                _PREVIEW_OWNER.reset(owner)
                _TURN_FOLDERS.reset(token)

    @staticmethod
    def keep_scratch_for_images(root: Path, folder: Path, remove: Callable[[Path], None]) -> bool:
        """Let ViewImage inspect the finished run's renders until this turn ends."""
        turn = _TURN_SCRATCH.get()
        if turn is None:
            return False
        cleanup, owners = turn
        cleanup.callback(remove, folder)
        owners[folder] = (root.resolve(), current_agent.get())
        return True

    def __init__(
        self,
        root: str | Path,
        *,
        extra_readable: Sequence[str | Path] = (),
        extra_writable: Sequence[str | Path] = (),
        extra_deletable: Sequence[str | Path] = (),
        current_access: _Access | None = None,
        protected: Sequence[str | Path] = (),
        create_root: bool = True,
        skill_reference: Callable[[str, str], Path] | None = None,
    ) -> None:
        self.root = _scope_folder(root)
        self._current_access = current_access
        self._read_check = _READ_CHECK.get()
        self.skill_reference = skill_reference
        self.preview_reference: Callable[[str], None] | None = None
        self.preview_generation: Callable[[str], str | None] | None = None
        self.viewer_scope: Callable[[], WorkspaceScope | None] | None = None
        self._protected = [_scope_folder(p) for p in protected]
        if create_root:
            self.root.mkdir(parents=True, exist_ok=True)
        self._extra_deletable = [_scope_folder(p) for p in extra_deletable]
        self._extra_writable = [_scope_folder(p) for p in extra_writable] + self._extra_deletable
        self._extra_readable = [_scope_folder(p) for p in extra_readable] + self._extra_writable

    @property
    def extra_readable(self) -> list[Path]:
        return [p for p in self._extra_readable if _still_allowed(p, current=self._current_access)]

    @property
    def extra_writable(self) -> list[Path]:
        return [
            p
            for p in self._extra_writable
            if _still_allowed(p, write=True, current=self._current_access)
        ]

    def viewer_source(self, path: str) -> Path:
        """A queued viewer must still open the same file in the current conversation."""
        source = self.resolve(path)
        if self.viewer_scope is not None:
            current = self.viewer_scope()
            if current is None or current.resolve(path) != source:
                raise PermissionError
        return source

    def resolve(
        self, path: str, *, write: bool = False, delete: bool = False, image: bool = False
    ) -> Path:
        """`delete` covers removing, moving or renaming: only the root and the folders set to
        "Read, write and delete" allow it. A file a rule keeps from being read can't be changed
        either, as an edit shows or carries what it holds; removing one shows nothing."""
        resolved = self._allowed(path, write=write, delete=delete, image=image)
        if self._read_check is not None and not delete:
            made = _MADE.get()
            if made is not None and write and not resolved.exists():
                made.add(resolved)
            elif made is None or resolved not in made:
                self._read_check(path, resolved)
        return resolved

    def check_readable(self, path: Path) -> Path:
        """The rules on reading, for a file a tool opens without `resolve`, or every file of a
        folder it opens or moves whole."""
        private_history.check(path, contents=True)
        if self._read_check is not None:
            self._read_check(str(path), path.resolve())
            for folder, _, names in os.walk(path):
                for name in names:
                    self._read_check(os.path.join(folder, name), Path(folder) / name)
        return path

    def _protects(self, path: Path, delete: bool) -> bool:
        # Moving a folder removes its contents from their original locations too.
        return any(
            self._under(path, item) or (delete and self._under(item, path) and item.is_dir())
            for item in self._protected
        )

    def _allowed(self, path: str, *, write: bool, delete: bool, image: bool) -> Path:
        _check_path_parts(path)
        # Replacing an existing lock file takes it away as surely as deleting it.
        if _is_office_lock_file(path) and (
            delete or write and (self.root / path.replace("\\", "/")).exists()
        ):
            raise PermissionError(_OFFICE_LOCK_REFUSAL.format(path=path))
        # Anchor a bare lock name before home expansion. Take only the leaf,
        # then resolve and check the result as usual (including symlinks).
        name = Path(path).name
        if name.startswith("~$") and len(Path(path).parts) == 1:
            path = str(self.root / name)
        candidate = Path(path).expanduser()
        # The home folder can introduce components absent from the requested name.
        _check_path_parts(candidate)
        resolved = (
            candidate.resolve() if candidate.is_absolute() else (self.root / candidate).resolve()
        )
        private_history.check(resolved, contents=delete)
        _check_path_parts(resolved)
        if resolved.name.startswith("~$") and (delete or write and resolved.exists()):
            raise PermissionError(_OFFICE_LOCK_REFUSAL.format(path=path))
        write = write or delete
        if write and self._protects(resolved, delete):
            # The model writes files in Accept Edits without asking, so a settings file it could
            # reach (a policy, a hook, a connector list) would be changed with nobody asked.
            raise PermissionError(
                f"Path is one of Coscribe's own settings files; only the user changes it, in "
                f"Settings: {path}"
            )
        if write and _is_folder_instructions(resolved):
            # A folder's notes, settings and connectors are instructions every later
            # conversation there follows: the model proposes a note with `Remember` and the
            # person's Save writes it; the rest only the person edits.
            raise PermissionError(
                f"{path} holds the folder's notes or settings; only the user changes them, or "
                "saves a note you offer with the Remember tool."
            )
        if delete:
            self._keep_in_place(path, resolved, _spelled_out(candidate))
        if self._under(resolved, self.root):
            return _without_office_lock_file(resolved, delete)
        if image and not write and (turn := _TURN_SCRATCH.get()):
            # A sibling script may share the TEMP parent. Grant only our own run directories,
            # using the resolved file so a link inside scratch cannot grant a different folder.
            for scratch, owner in tuple(turn[1].items()):
                if owner == (self.root, current_agent.get()) and self._under(resolved, scratch):
                    return resolved
        allowed = self._extra_writable if write else self._extra_readable
        for extra_root in allowed:
            if self._under(resolved, extra_root) and _still_allowed(
                extra_root, write=write, current=self._current_access
            ):
                if delete and not any(
                    self._under(resolved, p)
                    and _still_allowed(p, delete=True, current=self._current_access)
                    for p in self._extra_deletable
                ):
                    raise PermissionError(
                        f"{path} is in a folder that allows reading and writing but no deleting, "
                        "moving or renaming. The user can allow those by adding the folder in "
                        'Settings > Environments as "Read, write and delete".'
                    )
                return _without_office_lock_file(resolved, delete)
        verb = "written to" if write else "read"
        message = f"Path cannot be {verb} -- outside any allowed directory: {path}"
        from .exec import suggested_folder

        folder = suggested_folder(str(resolved))
        if folder is None:
            raise PermissionError(message)
        access = "write" if write else "read"
        hint = (
            "If the work needs it, ask the user: UseTool with name RequestFolderAccess and "
            f'arguments {{"folder": {json.dumps(folder)}, "access": "{access}", "reason": "..."}}.'
        )
        raise NeedsPermission("folder", folder, message, hint)

    def _keep_in_place(self, path: str, *places: Path) -> None:
        """The person's accepted rules and notes are looked for in the workspace's `.coscribe`, so
        neither that folder nor the workspace that holds it is moved, renamed or removed."""
        if any(_is_coscribe_folder(place) for place in places):
            raise PermissionError(
                f"{path} is where the folder's settings, notes and skills are kept, so it stays "
                "where it is; only the user moves or renames it."
            )
        if self._under(self.root, places[0]):
            raise PermissionError(
                f"{path} is or holds the workspace folder, so it stays where it is; only the user "
                "moves or renames it. Move the files in it instead."
            )

    def relative(self, path: Path) -> str:
        for candidate_root in (self.root, *self._extra_readable):
            try:
                return path.relative_to(candidate_root).as_posix()
            except ValueError:
                continue
        # Only reachable for a path that never went through resolve() (e.g.
        # a caller building a display string by hand) -- fall back to the
        # absolute path rather than raising, since this is display-only.
        return str(path)

    @staticmethod
    def _under(path: Path, root: Path) -> bool:
        try:
            path.relative_to(root)
            return True
        except ValueError:
            return False


_FOLDER_INSTRUCTIONS = ("memory.md", "settings.json", "settings.local.json", "mcp.json")


def _is_coscribe_folder(path: Path) -> bool:
    return path.name.casefold() == ".coscribe"


def _spelled_out(path: Path) -> Path:
    """The path as written, without `.` and `..`: resolving would follow a link of that name."""
    return Path(os.path.normpath(path))


def _is_folder_instructions(path: Path) -> bool:
    if any(
        p.name.casefold() == "memory" and p.parent.name.casefold() == ".coscribe"
        for p in (path, *path.parents)
    ):
        return True
    return (
        path.name.casefold() in _FOLDER_INSTRUCTIONS and path.parent.name.casefold() == ".coscribe"
    )

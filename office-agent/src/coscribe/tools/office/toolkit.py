"""The workspace-scoped file checks every office toolkit starts from."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from .._workspace import WorkspaceScope


class WorkspaceToolkit:
    def __init__(
        self,
        root: str | Path,
        *,
        state_dir: str | Path | None = None,
        extra_readable: Sequence[str | Path] = (),
        extra_writable: Sequence[str | Path] = (),
    ) -> None:
        self._scope = WorkspaceScope(
            root, extra_readable=extra_readable, extra_writable=extra_writable
        )
        self._state_dir = Path(state_dir) if state_dir is not None else None

    def _check_readable(self, path: str) -> Path:
        file_path = self._scope.resolve(path)
        if not file_path.exists():
            raise ValueError(f"File does not exist: {path}")
        if not file_path.is_file():
            raise ValueError(f"Path is not a file: {path}")
        return file_path

    def _check_writable(self, path: str, overwrite: bool) -> Path:
        file_path = self._scope.resolve(path, write=True)
        if file_path.exists() and file_path.is_dir():
            raise ValueError(f"Path is a directory: {path}")
        if file_path.exists() and not overwrite:
            raise FileExistsError(f"File already exists: {path}")
        file_path.parent.mkdir(parents=True, exist_ok=True)
        return file_path

    def _check_editable(self, path: str) -> Path:
        """Like `_check_readable`, but resolved through the write-permitted
        scope -- the tracked-change tools edit an existing file in place, so
        they need both: the file must already exist (unlike `WriteDocument`,
        these tools have nothing to write if it doesn't), and the location
        must be one the caller is allowed to write back to."""
        file_path = self._scope.resolve(path, write=True)
        if not file_path.exists():
            raise ValueError(f"File does not exist: {path}")
        if not file_path.is_file():
            raise ValueError(f"Path is not a file: {path}")
        return file_path

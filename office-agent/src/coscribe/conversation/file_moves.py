"""Where a file a conversation knew by an old path is now.

A conversation's record names files by the path a call used. After the Artifacts page or another
conversation renames one, that path is free for an unrelated file, so each rename of a registered
artifact is kept with its time, and a call made before it follows the file it touched."""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from ..tools import WorkspaceScope

_Move = dict[str, str]
_FIELDS = {"id", "from", "to", "at"}


def path_key(path: str | Path) -> str:
    return os.path.normcase(str(path))


class FileMoves:
    """The renames of registered artifacts, oldest first, in one JSON file under the state dir."""

    def __init__(self, state_dir: str | Path) -> None:
        self._path = Path(state_dir) / "artifact-moves.json"
        self._registry = Path(state_dir) / "artifacts.json"

    def rows(self, *, strict: bool = False) -> list[_Move]:
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
            rows = [m for m in data if isinstance(m, dict) and _FIELDS <= m.keys()]
            if not rows:
                return []
            entries = json.loads(self._registry.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return []
        except (OSError, ValueError):
            if strict:
                raise OSError("Cannot verify the record of renamed files") from None
            return []
        # An artifact's last rename did not happen if the registry still has it where it was.
        places = {e.get("id"): e.get("location") for e in entries if isinstance(e, dict)}
        last = {m["id"]: m for m in rows}
        return [m for m in rows if m is not last[m["id"]] or places.get(m["id"]) != m["from"]]

    def left(self, path: Path) -> bool:
        return any(path_key(move["from"]) == path_key(path) for move in self.rows())

    def replace(self, rows: list[_Move]) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._path.with_suffix(".tmp")
        try:
            tmp.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, self._path)
        except OSError:
            tmp.unlink(missing_ok=True)
            raise


def move_row(artifact: str, source: Path, target: Path) -> _Move:
    at = datetime.now(UTC).isoformat()
    return {"id": artifact, "from": str(source), "to": str(target), "at": at}


class Followed:
    """The paths of one conversation's calls, read as the files they touched. `renamed` ends up
    with each path the conversation knew whose file is elsewhere now, and that no later call of
    its own used again."""

    def __init__(self, moves: list[_Move], scope: WorkspaceScope) -> None:
        self._moves = moves
        self._scope = scope
        self.renamed: dict[str, str] = {}

    def since(self, called_at: str | None) -> Callable[[str], str]:
        """For a call made at that time. One without a time predates every recorded rename."""
        return lambda path: self._follow(path, called_at or "")

    def _follow(self, path: str, called_at: str) -> str:
        if not self._moves:
            return path
        try:
            start = str(self._scope.resolve(path))
        except (PermissionError, OSError, ValueError):
            return path
        now = start
        for move in self._moves:
            if move["at"] >= called_at and path_key(move["from"]) == path_key(now):
                now = move["to"]
        if path_key(now) == path_key(start):
            self.renamed.pop(path_key(start), None)
            return path
        self.renamed[path_key(start)] = now
        return now

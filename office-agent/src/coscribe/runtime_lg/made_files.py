"""Which files a conversation's own tool calls brought into being, told as they happen: whether
the file was there before the call is known only then, and it decides whether deleting the
conversation may offer the file for the Recycle Bin. Nothing here reaches the model; the edit
guard (`edit_guard.py`) calls it around every tool call."""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

from .tool_deferral import unwrap_use_tool_call


class MadeFiles:
    """`on_write(path, created)` after each successful write: `created` when nothing was at
    `path` before the call. A script tells what it wrote and created in its result."""

    def __init__(
        self,
        resolve: Callable[[str], Path],
        write_tools: Iterable[str],
        script_tools: Iterable[str],
        on_write: Callable[[Path, bool], None],
    ) -> None:
        self._resolve = resolve
        self._writes = frozenset(write_tools)
        self._scripts = frozenset(script_tools)
        self._on_write = on_write

    def before(self, request: Any) -> tuple[str, Path | None, tuple[int, int] | None]:
        """The call's tool, the file its `path` names and that file's state now (None: absent)."""
        call = request.tool_call
        name, args = unwrap_use_tool_call(call["name"], call["args"])
        given = args.get("path")
        if name not in self._writes or not isinstance(given, str):
            return name, None, None
        try:
            target = self._resolve(given)
        except (OSError, ValueError, PermissionError):
            return name, None, None
        return name, target, _state(target)

    def after(
        self, before: tuple[str, Path | None, tuple[int, int] | None] | None, result: Any
    ) -> None:
        if before is None or getattr(result, "status", None) == "error":
            return
        name, target, was = before
        # Some write tools only read the file `path` names (a conversion writes elsewhere): one
        # the call left as it was is not told.
        now = _state(target) if target is not None else None
        if target is not None and now is not None and now != was:
            self._on_write(target, was is None)
        if name in self._scripts:
            for path, created in _script_writes(getattr(result, "content", None)):
                try:
                    self._on_write(self._resolve(path), created)
                except (OSError, ValueError, PermissionError):
                    continue


def _script_writes(content: Any) -> list[tuple[str, bool]]:
    try:
        result = json.loads(content) if isinstance(content, str) else None
    except ValueError:
        return []
    if not isinstance(result, dict) or not isinstance(result.get("files_written"), list):
        return []
    created = result.get("files_created")
    made = set(created) if isinstance(created, list) else set()
    return [(p, p in made) for p in result["files_written"] if isinstance(p, str)]


def _state(path: Path) -> tuple[int, int] | None:
    try:
        info = path.stat()
    except OSError:
        return None
    return info.st_mtime_ns, info.st_size

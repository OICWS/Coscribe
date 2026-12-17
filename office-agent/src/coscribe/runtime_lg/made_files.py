"""Which files a conversation's own tool calls brought into being, told as they happen: whether
the file was there before the call is known only then, and it decides whether deleting the
conversation may offer the file for the Recycle Bin. Nothing here reaches the model; the edit
guard (`edit_guard.py`) calls it around every tool call."""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any, NamedTuple

from .tool_deferral import unwrap_use_tool_call


class Before(NamedTuple):
    """A call's tool, the file its `path` names and that file's state then (None: absent), and
    for a move, its source and destination."""

    name: str
    target: Path | None
    was: tuple[int, int] | None
    move: tuple[Path, Path] | None = None
    records: tuple[tuple[Path, tuple[int, int] | None], ...] = ()


class MadeFiles:
    """`on_write(path, created)` after each successful write: `created` when nothing was at
    `path` before the call. A script tells what it wrote and created in its result.
    `on_move(source, destination)` after a call took the file at `source` to `destination`."""

    def __init__(
        self,
        resolve: Callable[[str], Path],
        write_tools: Iterable[str],
        script_tools: Iterable[str],
        on_write: Callable[[Path, bool], None],
        on_move: Callable[[Path, Path], None] | None = None,
    ) -> None:
        self._resolve = resolve
        self._writes = frozenset(write_tools)
        self._scripts = frozenset(script_tools)
        self._on_write = on_write
        self._on_move = on_move

    def before(self, request: Any) -> Before:
        call = request.tool_call
        name, args = unwrap_use_tool_call(call["name"], call["args"])
        if name not in self._writes:
            return Before(name, None, None)
        move = self._move(args)
        given = args.get("path")
        if not isinstance(given, str):
            return Before(name, None, None, move)
        try:
            target = self._resolve(given)
        except (OSError, ValueError, PermissionError):
            return Before(name, None, None)
        pages = args.get("pages_dir")
        if name == "BuildPresentation" and isinstance(pages, str):
            from ..tools.office.pptx import build_records

            try:
                records = tuple(
                    (p, _state(p)) for p in build_records(self._resolve(pages)) if p.resolve() == p
                )
                return Before(name, target, _state(target), records=records)
            except (OSError, ValueError):
                pass
        return Before(name, target, _state(target))

    def _move(self, args: dict[str, Any]) -> tuple[Path, Path] | None:
        source, destination = args.get("source"), args.get("destination")
        if self._on_move is None or not isinstance(source, str) or not isinstance(destination, str):
            return None
        try:
            return self._resolve(source), self._resolve(destination)
        except (OSError, ValueError, PermissionError):
            return None

    def after(self, before: Before | None, result: Any) -> None:
        if before is None or getattr(result, "status", None) == "error":
            return
        name, target, was, move, records = before
        if move is not None and self._on_move is not None:
            source, destination = move
            # A copy leaves its source; only a call that took the file away moved it.
            if source != destination and not source.exists() and destination.exists():
                self._on_move(source, destination)
        # Some write tools only read the file `path` names (a conversion writes elsewhere): one
        # the call left as it was is not told.
        now = _state(target) if target is not None else None
        if target is not None and now is not None and now != was:
            self._on_write(target, was is None)
            for member, prior in records:
                current = _state(member)
                if current is not None and current != prior and member.resolve() == member:
                    self._on_write(member, prior is None)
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

"""A change to a Word, Excel or PowerPoint file is not made from a copy the person has since
edited in the app. The guard remembers what each such file looked like after the model last read
or wrote it; a write tool that finds it different now (the person edited it meanwhile, a turn is
long) answers with a tool result saying so instead of writing. The model reads again, which
brings in the person's edits, and repeats the change on that. Nothing here touches a tool's
schema or the prompt (decision 0001): the news arrives in a tool result."""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

from langchain.agents.middleware import AgentMiddleware
from langchain_core.messages import ToolMessage

from .made_files import MadeFiles
from .tool_deferral import unwrap_use_tool_call

GUARDED_SUFFIXES = frozenset({".docx", ".pptx", ".xlsx"})


def _digest(path: Path) -> str | None:
    try:
        with path.open("rb") as stream:
            return hashlib.file_digest(stream, "sha256").hexdigest()
    except OSError:
        return None


class EditGuardMiddleware(AgentMiddleware):
    """`resolve` turns a tool's `path` argument into the file it names (and raises for one outside
    the workspace); `write_tools` are the names of the tools that change a file; `script_tools`
    run the model's own code, which may change any file without naming it. `on_write`, when
    given, hears each file a call wrote and whether the call created it, and `on_move` each file a
    call moved (`made_files.py`)."""

    def __init__(
        self,
        resolve: Callable[[str], Path],
        write_tools: Iterable[str],
        script_tools: Iterable[str] = (),
        on_write: Callable[[Path, bool], None] | None = None,
        on_move: Callable[[Path, Path], None] | None = None,
        observed: Callable[[Path], bytes | None] | None = None,
        keep: dict[str, Callable[[Path, bytes, dict[str, Any]], None]] | None = None,
    ) -> None:
        super().__init__()
        self._keep = keep or {}
        self._resolve = resolve
        self._writes = frozenset(write_tools)
        self._scripts = frozenset(script_tools)
        self._seen: dict[Path, str] = {}
        self._observed = observed
        self._made = (
            MadeFiles(resolve, self._writes, self._scripts, on_write, on_move)
            if on_write is not None
            else None
        )

    def _target(self, request: Any) -> tuple[str, Path | None, str]:
        call = request.tool_call
        name, args = unwrap_use_tool_call(call["name"], call["args"])
        given = args.get("path")
        if not isinstance(given, str) or Path(given).suffix.lower() not in GUARDED_SUFFIXES:
            return name, None, ""
        try:
            return name, self._resolve(given), given
        except (OSError, ValueError, PermissionError):
            return name, None, ""

    def _refusal(self, request: Any, given: str) -> ToolMessage:
        call = request.tool_call
        return ToolMessage(
            content=(
                f"The last known version of {given} could not be confirmed, so nothing was "
                "written. Read it again and apply the proposed change to the current version."
            ),
            tool_call_id=call["id"],
            name=call["name"],
            status="error",
        )

    def _stale(self, name: str, path: Path | None, request: Any) -> bool:
        if path is None or name not in self._writes:
            return False
        if self._observed and (path.suffix.lower() != ".docx" or path not in self._seen):
            known = self._observed(path)
            if known is not None:
                if _digest(path) == known.hex():
                    return False
                self._keep_proposal(name, path, known, request)
                return True
        if path in self._seen and _digest(path) not in (None, self._seen[path]):
            self._keep_proposal(name, path, bytes.fromhex(self._seen[path]), request)
            return True
        return False

    def _keep_proposal(self, name: str, path: Path, base: bytes, request: Any) -> None:
        if keep := self._keep.get(name):
            call = request.tool_call
            _, arguments = unwrap_use_tool_call(call["name"], call["args"])
            keep(path, base, arguments)

    def _remember(self, name: str, path: Path | None, result: Any) -> None:
        if path is None or name in self._scripts or getattr(result, "status", None) == "error":
            return
        # The shared reader tracks confirmed script outputs. A workspace scan is
        # never a reason to copy the current disk digest into the guard.
        # Dedicated Word review tools still have a local snapshot until a fresh Read.
        shared = path.suffix.lower() != ".docx" or name in {"Read", "Edit", "MultiEdit"}
        if shared and self._observed and self._observed(path) is not None:
            self._seen.pop(path, None)
            return
        now = _digest(path)
        if now is not None:
            self._seen[path] = now

    def wrap_tool_call(self, request: Any, handler: Any) -> Any:
        name, path, given = self._target(request)
        if self._stale(name, path, request):
            return self._refusal(request, given)
        before = self._made.before(request) if self._made is not None else None
        result = handler(request)
        self._remember(name, path, result)
        if self._made is not None:
            self._made.after(before, result)
        return result

    async def awrap_tool_call(self, request: Any, handler: Any) -> Any:
        name, path, given = self._target(request)
        if self._stale(name, path, request):
            return self._refusal(request, given)
        before = self._made.before(request) if self._made is not None else None
        result = await handler(request)
        self._remember(name, path, result)
        if self._made is not None:
            self._made.after(before, result)
        return result

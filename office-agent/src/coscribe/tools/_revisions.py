"""One set of file digests per coordinator, including its format readers and scripts."""

from __future__ import annotations

import hashlib
import inspect
from collections.abc import Callable, Sequence
from functools import wraps
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ..runtime import get_tool_metadata
from ._file_locks import file_lock

if TYPE_CHECKING:
    from ._workspace import WorkspaceScope

Revisions = dict[Path, bytes]
_REVISION_ATTR = "_office_revisions"
OFFICE_SUFFIXES = {".pptx", ".xlsx"}


def _digest(path: Path) -> bytes:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").digest()


def office_tools_with_revisions(
    tools: list[Callable[..., Any]], scope: WorkspaceScope
) -> list[Callable[..., Any]]:
    # Standalone toolkit users also get revision checks. When folded into Read, all
    # the wrappers instead use the file toolkit's dictionary for this conversation.
    revisions: Revisions = {}
    return [_checked(tool, scope, revisions) for tool in tools]


def bind_revisions(tools: Sequence[Callable[..., Any]], revisions: Revisions) -> None:
    for tool in tools:
        if hasattr(tool, _REVISION_ATTR):
            setattr(tool, _REVISION_ATTR, revisions)


def _checked(
    tool: Callable[..., Any], scope: WorkspaceScope, revisions: Revisions
) -> Callable[..., Any]:
    signature = inspect.signature(tool)
    if "path" not in signature.parameters:
        return tool
    write = get_tool_metadata(tool).risk_category == "WRITE_LOCAL"

    @wraps(tool)
    def checked(*args: Any, **kwargs: Any) -> Any:
        name = signature.bind(*args, **kwargs).arguments["path"]
        if Path(name).suffix.lower() not in OFFICE_SUFFIXES:
            return tool(*args, **kwargs)
        path = scope.resolve(name, write=write)
        known: Revisions = getattr(checked, _REVISION_ATTR)
        # locked_by_path re-enters this same lock, so no other tool can save
        # between the comparison, the operation and remembering its result.
        with file_lock(path):
            if write and path in known and (not path.is_file() or _digest(path) != known[path]):
                raise ValueError(f"{name} changed since this conversation read it. Read it again.")
            result = tool(*args, **kwargs)
            if write and isinstance(result, dict) and result.get("saved_as_copy"):
                path = path.with_name(Path(result["path"]).name)
            if path.is_file():
                known[path] = _digest(path)
            return result

    setattr(checked, _REVISION_ATTR, revisions)
    return checked


def refresh_written(root: Path, result: dict[str, object], revisions: Revisions | None) -> None:
    written = result.get("files_written")
    if revisions is None or not isinstance(written, list):
        return
    for name in written:
        if Path(name).suffix.lower() not in OFFICE_SUFFIXES:
            continue
        try:
            path = (root / name).resolve()
            if path.is_relative_to(root.resolve()):
                with file_lock(path):
                    revisions[path] = _digest(path)
        except OSError:
            # A file can disappear between the workspace scan and the refresh.
            continue

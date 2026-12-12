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
_SCOPE_ATTR = "_office_revision_scope"
OFFICE_SUFFIXES = {".pptx", ".xlsx"}


def _digest(path: Path) -> bytes:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").digest()


def mark_office_tools(
    tools: list[Callable[..., Any]], scope: WorkspaceScope
) -> list[Callable[..., Any]]:
    # Only the deck and workbook tool tables opt in. Keep their narrower folder
    # permissions even when the file tools also have access to internal folders.
    for tool in tools:
        if "path" in inspect.signature(tool).parameters:
            setattr(tool, _SCOPE_ATTR, scope)
    return tools


def bind_revisions(
    tools: Sequence[Callable[..., Any]], revisions: Revisions
) -> list[Callable[..., Any]]:
    bound = []
    for tool in tools:
        scope = getattr(tool, _SCOPE_ATTR, None)
        bound.append(_checked(tool, scope, revisions) if scope is not None else tool)
    return bound


def _checked(
    tool: Callable[..., Any], scope: WorkspaceScope, revisions: Revisions
) -> Callable[..., Any]:
    signature = inspect.signature(tool)
    write = get_tool_metadata(tool).risk_category == "WRITE_LOCAL"

    @wraps(tool)
    def checked(*args: Any, **kwargs: Any) -> Any:
        name = signature.bind(*args, **kwargs).arguments["path"]
        if Path(name).suffix.lower() not in OFFICE_SUFFIXES:
            return tool(*args, **kwargs)
        path = scope.resolve(name, write=write)
        # locked_by_path re-enters this same lock, so no other tool can save
        # between the comparison, the operation and remembering its result.
        with file_lock(path):
            if (
                write
                and path in revisions
                and (not path.is_file() or _digest(path) != revisions[path])
            ):
                raise ValueError(f"{name} changed since this conversation read it. Read it again.")
            result = tool(*args, **kwargs)
            if write and isinstance(result, dict) and result.get("saved_as_copy"):
                path = path.with_name(Path(result["path"]).name)
            if path.is_file():
                revisions[path] = _digest(path)
            return result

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

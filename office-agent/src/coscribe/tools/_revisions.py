"""A coordinator shares tools across agents. Each reader needs its own revisions."""

from __future__ import annotations

import base64
import hashlib
import inspect
import os
from collections.abc import Callable, Sequence
from contextvars import ContextVar
from functools import wraps
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ..runtime import SAVED_STEP, current_agent, get_tool_metadata
from ._file_locks import file_lock, write_atomically

if TYPE_CHECKING:
    from ._workspace import WorkspaceScope

Revisions = dict[str, dict[Path, bytes]]
_SCOPE_ATTR = "_office_revision_scope"
OFFICE_SUFFIXES = {".pptx", ".xlsx", ".docx"}


# WorkflowAgentRunner gives each pass a fresh context. Only an approved report
# path in that pass can update this task's undo copy.
report_undo: ContextVar[tuple[Path, Path | None] | None] = ContextVar("report_undo", default=None)


def save_with_undo(path: Path, previous: bytes | None, save: Callable[[], None]) -> None:
    """Called under the resolved file lock, after the tool validates the revision."""
    binding = report_undo.get()
    if previous is None or binding is None or binding[0] != path:
        save()
        return

    if binding[1] is None:
        raise FileExistsError("This report permission only allows creating a new file.")

    def stage(candidate: Path) -> None:
        if path.suffix.lower() not in OFFICE_SUFFIXES:
            previous.decode("utf-8")
        candidate.write_bytes(previous)
        save()  # A failed save discards the candidate and preserves the last undo.

    write_atomically(binding[1], stage)


def observations(by_agent: Revisions) -> dict[Path, bytes]:
    # The saved step is a trusted tool call in the same run, not a delegated reader.
    actor = current_agent.get()
    return by_agent.setdefault("" if actor == SAVED_STEP else actor, {})


def _digest(path: Path) -> bytes:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").digest()


def mark_office_tools(
    tools: list[Callable[..., Any]], scope: WorkspaceScope
) -> list[Callable[..., Any]]:
    # Deck, workbook and Word tools opt in. Keep their narrower folder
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
    tool: Callable[..., Any], scope: WorkspaceScope, by_agent: Revisions
) -> Callable[..., Any]:
    signature = inspect.signature(tool)
    write = get_tool_metadata(tool).risk_category == "WRITE_LOCAL"

    @wraps(tool)
    def checked(*args: Any, **kwargs: Any) -> Any:
        arguments = signature.bind(*args, **kwargs).arguments
        name = arguments["path"]
        path = scope.resolve(name, write=write)
        if path.suffix.lower() not in OFFICE_SUFFIXES:
            return tool(*args, **kwargs)
        # locked_by_path re-enters this same lock, so no other tool can save
        # between the comparison, the operation and remembering its result.
        with file_lock(path):
            revisions = observations(by_agent)
            if (
                write
                and path in revisions
                and (not path.is_file() or _digest(path) != revisions[path])
            ):
                keep = get_tool_metadata(tool).keep_conflict
                if keep is not None:
                    keep(path, revisions[path], arguments)
                raise ValueError(f"{name} changed since this conversation read it. Read it again.")
            binding = report_undo.get() if write else None
            if binding and binding[0] == path and path.is_file():
                result = _save_report(path, lambda: tool(*args, **kwargs))
            else:
                result = tool(*args, **kwargs)
            # With no pages the engine only describes the input template.
            if tool.__name__ == "BuildPresentation" and "path" not in result:
                return result
            if write and isinstance(result, dict) and result.get("saved_as_copy"):
                path = path.with_name(Path(result["path"]).name)
            if path.is_file():
                revisions[path] = _digest(path)
            return result

    return checked


def write_report_package(path: Path, serialize: Callable[[Path], None]) -> None:
    """Finish the scheduled Word or PowerPoint ZIP before replacing the live report."""
    binding = report_undo.get()
    if binding and binding[0] == path:
        write_atomically(path, serialize)
    else:
        serialize(path)


def _save_report(path: Path, write: Callable[[], Any]) -> Any:
    """Stage exact package bytes under the writer lock. A fallback copy left the target alone."""
    class SavedElsewhere(Exception):
        pass

    previous = path.read_bytes()
    failure: Exception | None = None
    result: Any = None

    def publish() -> None:
        nonlocal result, failure
        try:
            result = write()
        except Exception as exc:
            # Excel can publish before updating caches. Commit the staged undo
            # unless the report is demonstrably intact, then surface the same error.
            try:
                unchanged = path.read_bytes() == previous
            except OSError:
                unchanged = False
            if unchanged:
                raise
            failure = exc
            return
        if isinstance(result, dict) and result.get("saved_as_copy"):
            raise SavedElsewhere

    try:
        save_with_undo(path, previous, publish)
    except SavedElsewhere:
        pass
    if failure is not None:
        raise failure
    return result


def _label(digest: bytes) -> str:
    # Keep both SHA-256 values in a short filename under the Windows scratch path.
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


class ScriptOutputs:
    """An observation can advance only to bytes reported by a writer in this invocation."""

    def __init__(self, revisions: Revisions | None) -> None:
        self.revisions = observations(revisions) if revisions is not None else {}
        self.watched = {
            _label(hashlib.sha256(os.path.normcase(str(p)).encode()).digest()): (p, digest)
            for p, digest in self.revisions.copy().items()
            if p.suffix.lower() in OFFICE_SUFFIXES
        }

    def confirm(self, scratch: Path, root: Path, writable: Sequence[Path]) -> None:
        if not self.watched:
            return
        # WorkspaceScope imports the script guard through the exec package.
        from ._workspace import WorkspaceScope

        scope = WorkspaceScope(root, extra_writable=writable)
        # Match against existing bindings only. A child cannot direct us to open a path.
        try:
            markers = os.listdir(scratch)
        except OSError:
            return
        for marker in markers:
            key, _, output = marker.partition(".")
            if key not in self.watched:
                continue
            path, before = self.watched[key]
            with file_lock(path):
                try:
                    if (
                        self.revisions.get(path) != before
                        or scope.resolve(str(path), write=True) != path
                    ):
                        continue
                    if path.is_file() and _label(current := _digest(path)) == output:
                        self.revisions[path] = current
                except (OSError, ValueError, RuntimeError):
                    # An unconfirmed output leaves the last observation intact.
                    continue

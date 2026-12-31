"""A coordinator shares tools across agents. Each reader needs its own revisions."""

from __future__ import annotations

import base64
import hashlib
import inspect
import os
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from copy import deepcopy
from datetime import UTC, datetime
from functools import wraps
from io import BytesIO
from pathlib import Path
from typing import TYPE_CHECKING, Any, NamedTuple
from uuid import uuid4
from zipfile import BadZipFile, ZipFile

from ..runtime import SAVED_STEP, current_agent, get_tool_metadata
from ._changed_slides import stop_watching, watch_slides
from ._document_commit import CommitFiles, SingleFileCommit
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


class _Checked(NamedTuple):
    source: bytes
    basis: object
    outputs: dict[Path, bytes]
    result: dict[str, Any]
    time: str


_turn_checks: ContextVar[dict[tuple[object, ...], _Checked] | None] = ContextVar(
    "turn_checks", default=None
)


_turn_marks: ContextVar[set[tuple[object, ...]] | None] = ContextVar("turn_marks", default=None)
# For a file that began this request as a copy: the file it was copied from, and its digest.
_turn_sources: ContextVar[dict[Path, tuple[Path, bytes]] | None] = ContextVar(
    "turn_sources", default=None
)


@contextmanager
def checks_for_turn() -> Iterator[None]:
    # Tool workers inherit this context, while the toolkit itself outlives many turns.
    token = _turn_checks.set({})
    marks = _turn_marks.set(set())
    sources = _turn_sources.set({})
    looks = watch_slides()
    try:
        yield
    finally:
        stop_watching(looks)
        _turn_sources.reset(sources)
        _turn_marks.reset(marks)
        _turn_checks.reset(token)


def mark_this_turn(*key: object) -> bool:
    """Record that this reader did `key` in this request; whether it had done so already.
    Outside a request nothing is recorded and the answer is always False."""
    marks = _turn_marks.get()
    if marks is None:
        return False
    key = (current_agent.get(), *key)
    seen = key in marks
    marks.add(key)
    return seen


def marked_this_turn(*key: object) -> bool:
    marks = _turn_marks.get()
    return marks is not None and (current_agent.get(), *key) in marks


def start_this_turn(path: Path, source: Path, content: bytes) -> bool:
    """Record that `path` began this request as a copy of `source`, which held `content`. The
    first record stays; whether it is this one."""
    sources = _turn_sources.get()
    if sources is None:
        return False
    # A copy of a copy began as the first of them, with what that one held.
    record = sources.get(source) or (source, hashlib.sha256(content).digest())
    return sources.setdefault(path, record) == record


def source_this_turn(path: Path) -> Path | None:
    found = (_turn_sources.get() or {}).get(path)
    return found[0] if found else None


class TurnCheck:
    """A result belongs to one reader and request, including any files it produced."""

    def __init__(self, tool: str, source: Path, *options: object, basis: object = None) -> None:
        self._checks = _turn_checks.get()
        self._key = current_agent.get(), tool, source, *options
        self._source = source
        # Unlike request options, a changed build record replaces the prior result.
        self._basis = basis
        self._before = _revision(source) if self._checks is not None else None

    def previous(self) -> dict[str, Any] | None:
        if self._checks is None or self._before is None:
            return None
        prior = self._checks.get(self._key)
        if prior is None or prior.source != self._before or prior.basis != self._basis:
            return None
        if any(_revision(path) != digest for path, digest in prior.outputs.items()):
            return None
        return {
            "reuse_note": f"unchanged since your check at {prior.time}",
            **deepcopy(prior.result),
        }

    def remember(self, result: dict[str, Any], outputs: Sequence[Path] = ()) -> None:
        if self._checks is None or self._before is None:
            return
        hashes = {}
        for path in outputs:
            digest = _revision(path)
            if digest is None:
                return
            hashes[path] = digest
        # An external editor can save while the office program is working.
        if _revision(self._source) == self._before:
            self._checks[self._key] = _Checked(
                self._before,
                self._basis,
                hashes,
                deepcopy(result),
                datetime.now(UTC).strftime("%H:%M:%S UTC"),
            )


def _revision(path: Path) -> bytes | None:
    try:
        return _digest(path) if path.is_file() and not path.is_symlink() else None
    except OSError:
        return None


def mark_office_tools(
    tools: list[Callable[..., Any]], scope: WorkspaceScope
) -> list[Callable[..., Any]]:
    # Deck, workbook and Word tools opt in. Keep their narrower folder
    # permissions even when the file tools also have access to internal folders.
    for tool in tools:
        if "path" in inspect.signature(tool).parameters:
            setattr(tool, _SCOPE_ATTR, scope)
    return tools


# (result, name, bytes before, path, file written) -> the result to give.
AfterAWrite = Callable[[Any, str, bytes | None, Path, Path], Any]


def bind_revisions(
    tools: Sequence[Callable[..., Any]], revisions: Revisions, after_a_write: AfterAWrite
) -> list[Callable[..., Any]]:
    bound = []
    for tool in tools:
        scope = getattr(tool, _SCOPE_ATTR, None)
        bound.append(_checked(tool, scope, revisions, after_a_write) if scope is not None else tool)
    return bound


def _checked(
    tool: Callable[..., Any],
    scope: WorkspaceScope,
    by_agent: Revisions,
    after_a_write: AfterAWrite,
) -> Callable[..., Any]:
    signature = inspect.signature(tool)
    write = get_tool_metadata(tool).risk_category == "WRITE_LOCAL"

    @scope.making()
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
            before = path.read_bytes() if write and path.is_file() else None
            binding = report_undo.get() if write else None
            if binding and binding[0] == path and path.is_file():
                result = _save_report(path, lambda: tool(*args, **kwargs))
            else:
                result = tool(*args, **kwargs)
            # With no pages the engine only describes the input template.
            if tool.__name__ == "BuildPresentation" and "path" not in result:
                return result
            written = path
            if write and isinstance(result, dict) and result.get("saved_as_copy"):
                written = path.with_name(Path(result["path"]).name)
            if written.is_file():
                revisions[written] = _digest(written)
            return after_a_write(result, name, before, path, written)

    return checked


class WholeFileWrite(SingleFileCommit):
    """Bind the destination and optional Office template before rendering starts."""

    def __init__(
        self, scope: WorkspaceScope, path: str, action: str, overwrite: bool, template: str | Path
    ) -> None:
        self.scope = scope
        self.path = path
        self.template_path = template
        self.replacing = scope.resolve(path, write=True).is_file()
        self.files = self.resolve()
        evidence = {"operation_id": uuid4().hex, "actor": current_agent.get(), "action": action}
        super().__init__({}, evidence, lambda _: None)
        self.capture()
        base = self.evidence["base"]
        if base["target"] is not None and (not overwrite or not self.replacing):
            raise ValueError(self.changed)
        self.template: BytesIO | None = None
        if template:
            source = "template" if "template" in self.files.inputs else "previous"
            data = self.files.inputs[source].read_bytes()
            if hashlib.sha256(data).hexdigest() != base[source]:
                raise ValueError(self.changed)
            self.template = BytesIO(data)
        # ZIP writers can keep a file handle open on an exception. Render in
        # memory so Windows can always remove a failed stage.
        self.package = BytesIO()

    def resolve(self) -> CommitFiles:
        target = self.scope.resolve(self.path, write=True)
        inputs = {"previous": target} if self.replacing else {}
        if self.template_path:
            # Registered templates have a catalog path. A caller-supplied path
            # must still be readable in this workspace when the write commits.
            template = self.template_path
            if isinstance(template, str):
                template = self.scope.resolve(template)
            if template != target or not self.replacing:
                inputs["template"] = template
        return CommitFiles(inputs, target)

    def prepare(self, inputs: dict[str, BytesIO], stage: Path) -> dict[str, Any]:
        stage.write_bytes(self.package.getvalue())
        if "previous" not in inputs:
            return {}
        previous = inputs["previous"]
        try:
            if self.evidence["action"] == "WriteDocument":
                with ZipFile(previous) as doc:
                    count = {"previous_parts": sum(not part.is_dir() for part in doc.infolist())}
            else:
                from pptx import Presentation

                count = {"previous_slides": len(Presentation(previous).slides)}
        except (BadZipFile, KeyError) as exc:
            raise ValueError("Could not verify the previous Office file.") from exc
        return {
            "receipt": {
                "requested": ["whole file replacement"],
                **count,
                "allowed_consequences": [],
                "collateral": [],
            }
        }

    def valid(self, data: BytesIO, report: dict[str, Any]) -> bool:
        # The full rendered package is the authorized replacement, including
        # any media, comments and template parts.
        return data.getvalue() == self.package.getvalue()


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
            # Some writers can fail after publication. Commit the staged undo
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

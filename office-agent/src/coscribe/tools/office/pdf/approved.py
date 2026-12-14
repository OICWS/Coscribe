"""Evidence for a single approved insertion. The caller owns its lifetime on the run."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
import threading
from collections.abc import Callable
from contextvars import ContextVar
from functools import wraps
from io import BytesIO
from pathlib import Path
from typing import Any

from ..._file_locks import file_lock
from ..._workspace import WorkspaceScope
from .edit import apply_edits

_CHANGED = "The approved PDF or its inputs changed. Review the files and start a new run."
_UNKNOWN = "Could not verify the previous PDF insertion. Check the file before starting a new run."
_active: ContextVar[ApprovedInsert | None] = ContextVar("approved_pdf", default=None)


def _digest(path: Path) -> str:
    if not path.is_file():
        raise ValueError(_CHANGED)
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _binding(paths: tuple[Path, Path, Path]) -> str:
    return hashlib.sha256(json.dumps([str(p) for p in paths]).encode()).hexdigest()


def _verify(path: Path, expected: str, pages: int) -> None:
    from pypdf import PdfReader

    if not path.is_file():
        raise ValueError(_UNKNOWN)
    data = BytesIO(path.read_bytes())
    if (
        hashlib.sha256(data.getbuffer()).hexdigest() != expected
        or len(PdfReader(data).pages) != pages
    ):
        raise ValueError(_UNKNOWN)


class ApprovedInsert:
    """The current call can prepare freely. Only its final publication competes with Stop."""

    def __init__(
        self,
        scope: Callable[[], WorkspaceScope],
        args: dict[str, Any],
        evidence: dict[str, Any],
        persist: Callable[[dict[str, Any]], None],
    ) -> None:
        self.scope = scope
        self.args = args
        self.evidence = evidence
        self.persist = persist
        self._gate = threading.Lock()
        self._stopped = self._publishing = False
        self.verified_files: list[dict[str, str]] = []

    def _paths(self) -> tuple[Path, Path, Path]:
        scope = self.scope()
        name = self.args["path"]
        return (
            scope.resolve(name),
            scope.resolve(self.args["ops"][0]["from"]),
            scope.resolve(self.args.get("save_as") or name, write=True),
        )

    def _snapshot(self) -> dict[str, Any]:
        source, insert, target = self._paths()
        original = _digest(source)
        destination = original if source == target else _digest(target) if target.exists() else None
        return {
            "binding": _binding((source, insert, target)),
            "source": original,
            "insert": _digest(insert),
            "target": destination,
        }

    def capture(self) -> None:
        self.evidence["base"] = self._snapshot()
        self.persist(self.evidence)

    def stop(self) -> bool:
        with self._gate:
            if self._publishing:
                return False
            self._stopped = True
            return True

    def wrap(self, tool: Callable[..., Any]) -> Callable[..., Any]:
        @wraps(tool)
        def call(**args: Any) -> Any:
            if args != self.args:
                raise ValueError(_CHANGED)
            # Only this synchronous invocation of the bound tool owns the receipt.
            token = _active.set(self)
            try:
                return tool(**args)
            finally:
                _active.reset(token)

        return call

    def reconcile(self) -> dict[str, Any]:
        paths = self._paths()
        if "expected" not in self.evidence or _binding(paths) != self.evidence["base"]["binding"]:
            raise ValueError(_UNKNOWN)
        target = paths[2]
        report = self.evidence["report"]
        _verify(target, self.evidence["expected"], report["pages"])
        self._record({**self.evidence, "verified": True})
        # A retry sees an existing file even if this operation created it.
        action = "created" if self.evidence["base"]["target"] is None else "edited"
        self.verified_files = [
            {"path": str(p), "action": "read"} for p in dict.fromkeys(paths[:2]) if p != target
        ]
        self.verified_files.append({"path": str(target), "action": action})
        return dict(report)

    def _record(self, evidence: dict[str, Any]) -> None:
        with self._gate:
            if self._stopped:
                raise ValueError("The run was stopped before the PDF was saved.")
            self._publishing = True
        self.persist(evidence)
        self.evidence = evidence

    def apply(self, source: Path, target: Path, insert: Path) -> dict[str, Any]:
        with file_lock(target):
            if self._paths() != (source, insert, target):
                raise ValueError(_CHANGED)
            if "expected" in self.evidence:
                return self.reconcile()
            base = self.evidence["base"]
            if _binding((source, insert, target)) != base["binding"]:
                raise ValueError(_CHANGED)
            # The parser must see the very bytes checked, even if another program
            # changes a file and puts the old version back during rendering.
            book, extra = BytesIO(source.read_bytes()), BytesIO(insert.read_bytes())
            if (
                hashlib.sha256(book.getbuffer()).hexdigest() != base["source"]
                or hashlib.sha256(extra.getbuffer()).hexdigest() != base["insert"]
            ):
                raise ValueError(_CHANGED)
            handle, name = tempfile.mkstemp(prefix=".coscribe-", suffix=".tmp", dir=target.parent)
            os.close(handle)
            stage = Path(name)
            try:
                report = apply_edits(book, stage, self.args["ops"], lambda _: extra)
                expected = _digest(stage)
                _verify(stage, expected, report["pages"])
                if self._snapshot() != base:
                    raise ValueError(_CHANGED)
                # The run record and the PDF cannot commit together. Persist the
                # exact candidate before replace, even if the reply never arrives.
                self._record({**self.evidence, "expected": expected, "report": report})
                if self._snapshot() != base or _digest(stage) != expected:
                    raise ValueError(_CHANGED)
                stage.replace(target)
                return self.reconcile()
            finally:
                stage.unlink(missing_ok=True)

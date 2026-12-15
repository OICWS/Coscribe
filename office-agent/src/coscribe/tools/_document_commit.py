"""Path reservations, publication and recovery (0076). The host owns the durable record."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
import threading
from abc import ABC, abstractmethod
from collections.abc import Callable, Iterator
from contextlib import ExitStack, contextmanager, suppress
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import Any

from ._file_locks import file_lock, replace_with_retry, write_atomically


@contextmanager
def reserve_files(*paths: Path) -> Iterator[None]:
    """Claim the same locks as the editors without waiting behind a stale multi-path request."""
    with ExitStack() as held:
        for path in sorted({p.resolve() for p in paths}):
            lock = file_lock(path)
            if not lock.acquire(blocking=False):
                raise OSError("Document revision conflict. Refresh the file and try again.")
            held.callback(lock.release)
        yield


def _digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


@dataclass(frozen=True)
class CommitFiles:
    inputs: dict[str, Path]
    target: Path
    dependencies: tuple[Path, ...] = ()

    def binding(self) -> str:
        # Keep the ordered path encoding and named input hashes from decision 0074.
        paths = [*self.inputs.values(), self.target, *self.dependencies]
        return hashlib.sha256(json.dumps([str(p) for p in paths]).encode()).hexdigest()

    def snapshot(self) -> dict[str, str | None]:
        hashes = {p: _digest(p) for p in dict.fromkeys(self.inputs.values())}
        if self.target not in hashes and self.target.exists():
            hashes[self.target] = _digest(self.target)
        return {
            "binding": self.binding(),
            **{name: hashes[path] for name, path in self.inputs.items()},
            "target": hashes.get(self.target),
            **{f"dependency:{i}": _digest(path) for i, path in enumerate(self.dependencies)},
        }


def _restore(path: Path, previous: bytes | None) -> None:
    if previous is None:
        path.unlink(missing_ok=True)
    else:
        write_atomically(path, lambda tmp: tmp.write_bytes(previous))


def _install(path: Path, data: bytes, rollback: ExitStack) -> None:
    previous = path.read_bytes() if path.exists() else None
    if previous == data:
        return
    write_atomically(path, lambda tmp: tmp.write_bytes(data))
    rollback.callback(_restore, path, previous)
    if _digest(path) != hashlib.sha256(data).hexdigest():
        raise OSError("Could not verify a document companion")


class SingleFileCommit(ABC):
    """One authorized edit. The host checks the live grant and attempt on every persist."""

    changed = "The document or its inputs changed. Review the files and start a new run."
    unknown = "Could not verify the previous save. Check the file before starting a new run."

    def __init__(
        self,
        args: dict[str, Any],
        evidence: dict[str, Any],
        persist: Callable[[dict[str, Any]], None],
    ) -> None:
        self.args = args
        self.evidence = evidence
        self._persist = persist
        self._gate = threading.Lock()
        self._stopped = False
        self._claimed = "expected" in evidence
        # Required outputs, in publication order. The primary file is always last.
        self.companions: dict[Path, bytes] = {}
        self.verified_files: list[dict[str, str]] = []

    @abstractmethod
    def resolve(self) -> CommitFiles:
        """Resolve current read and write access, including on recovery."""

    @abstractmethod
    def prepare(self, inputs: dict[str, BytesIO], stage: Path) -> dict[str, Any]:
        """Render the checked inputs into the private file and return a validation report."""

    @abstractmethod
    def valid(self, data: BytesIO, report: dict[str, Any]) -> bool:
        """Check format-specific invariants on the exact bytes being verified."""

    def _request(self, base: dict[str, Any]) -> str:
        # Attempts may change across retries. Identity, consent, inputs and selection may not.
        identity = [self.evidence[key] for key in ("operation_id", "actor", "action")]
        payload = json.dumps([identity, self.args, base], sort_keys=True, allow_nan=False)
        return "v1:" + hashlib.sha256(payload.encode()).hexdigest()

    def capture(self) -> None:
        if "base" in self.evidence:
            raise ValueError(self.changed)
        base = self._snapshot()
        self._record({**self.evidence, "base": base, "request": self._request(base)})

    def _snapshot(self) -> dict[str, str | None]:
        try:
            return self.resolve().snapshot()
        except FileNotFoundError as exc:
            raise ValueError(self.changed) from exc

    def stop(self) -> bool:
        with self._gate:
            if self._claimed:
                return False
            self._stopped = True
            return True

    def _record(self, evidence: dict[str, Any]) -> None:
        self._persist(evidence)
        self.evidence = evidence

    def _claim(self, evidence: dict[str, Any]) -> None:
        with self._gate:
            if self._stopped:
                raise ValueError("The run was stopped before the file was saved.")
            # A lost acknowledgement is uncertain. Only a fresh read may resolve it.
            self._claimed = True
            self._record(evidence)

    def _verify(self, path: Path, expected: str, report: dict[str, Any]) -> None:
        if not path.is_file():
            raise ValueError(self.unknown)
        data = BytesIO(path.read_bytes())
        if hashlib.sha256(data.getbuffer()).hexdigest() != expected or not self.valid(data, report):
            raise ValueError(self.unknown)

    def _check_request(self) -> str:
        request = self._request(self.evidence["base"])
        # The runtime authenticates legacy operations using their original action digest.
        if self.evidence.get("request", request) != request:
            raise ValueError(self.changed)
        return request

    def reconcile(self) -> dict[str, Any]:
        files = self.resolve()
        with file_lock(files.target):
            return self._confirm(files)

    def _confirm(self, files: CommitFiles) -> dict[str, Any]:
        request = self._check_request()
        base = self.evidence["base"]
        if (
            "expected" not in self.evidence
            or self.resolve() != files
            or files.binding() != base["binding"]
        ):
            raise ValueError(self.unknown)
        report = self.evidence["report"]
        self._verify(files.target, self.evidence["expected"], report)
        self._record({**self.evidence, "request": request, "verified": True})
        action = "created" if base["target"] is None else "edited"
        self.verified_files = [
            {"path": str(p), "action": "read"}
            for p in dict.fromkeys(files.inputs.values())
            if p != files.target
        ]
        self.verified_files.append({"path": str(files.target), "action": action})
        return dict(report)

    def commit(self, files: CommitFiles) -> dict[str, Any]:
        with file_lock(files.target):
            if self.resolve() != files:
                raise ValueError(self.changed)
            if "expected" in self.evidence:
                return self._confirm(files)
            request = self._check_request()
            base = self.evidence["base"]
            if files.binding() != base["binding"]:
                raise ValueError(self.changed)
            inputs = {name: BytesIO(path.read_bytes()) for name, path in files.inputs.items()}
            if any(
                hashlib.sha256(buf.getbuffer()).hexdigest() != base[key]
                for key, buf in inputs.items()
            ):
                raise ValueError(self.changed)
            handle, name = tempfile.mkstemp(
                prefix=".coscribe-", suffix=".tmp", dir=files.target.parent
            )
            os.close(handle)
            stage = Path(name)
            try:
                report = self.prepare(inputs, stage)
                expected = _digest(stage)
                self._verify(stage, expected, report)
                if self._snapshot() != base or self._request(base) != request:
                    raise ValueError(self.changed)
                self._claim(
                    {**self.evidence, "request": request, "expected": expected, "report": report}
                )
                with ExitStack() as rollback:
                    for path, data in self.companions.items():
                        _install(path, data, rollback)
                    if self._snapshot() != base or _digest(stage) != expected:
                        raise ValueError(self.changed)
                    replace_with_retry(stage, files.target)
                    rollback.pop_all()
                return self._confirm(files)
            finally:
                with suppress(OSError):
                    stage.unlink(missing_ok=True)

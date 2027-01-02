"""Path reservations, publication and recovery (0076). The host owns the durable record."""

from __future__ import annotations

import errno
import hashlib
import json
import os
import shutil
import sys
import tempfile
import threading
from abc import ABC, abstractmethod
from collections.abc import Callable, Iterator
from contextlib import ExitStack, contextmanager, suppress
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import Any
from uuid import uuid4

from .. import file_history
from ._file_locks import file_lock, publish_exclusive, replace_with_retry, write_atomically


class ReservationBusy(OSError):
    def __init__(self) -> None:
        super().__init__("Document revision conflict. Refresh the file and try again.")


if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    _kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    _open_file = _kernel.CreateFileW
    _open_file.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.c_void_p,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.HANDLE,
    ]
    _open_file.restype = wintypes.HANDLE
    _create = _kernel.CreateMutexW
    _create.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
    _create.restype = wintypes.HANDLE
    _wait = _kernel.WaitForSingleObject
    _wait.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    _wait.restype = wintypes.DWORD
    _release = _kernel.ReleaseMutex
    _release.argtypes = [wintypes.HANDLE]
    _close = _kernel.CloseHandle
    _close.argtypes = [wintypes.HANDLE]


@contextmanager
def _process_slot(path: Path) -> Iterator[None]:
    """Lock the resolved name, which survives atomic replacement of the file.
    No marker in the user's directory. Process death releases the reservation.
    """
    name = "Coscribe.Document." + hashlib.sha256(os.fsencode(os.path.normcase(path))).hexdigest()
    if sys.platform == "win32":
        handle = _create(None, False, "Global\\" + name)
        if not handle:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            status = _wait(handle, 0)
            if status == 258:  # WAIT_TIMEOUT
                raise ReservationBusy
            if status not in (0, 128):  # WAIT_OBJECT_0 or WAIT_ABANDONED
                raise ctypes.WinError(ctypes.get_last_error())
            try:
                yield
            finally:
                _release(handle)
        finally:
            _close(handle)
    elif sys.platform == "linux":
        # Linux CI: an abstract socket also reserves a name until its owner exits.
        import socket

        with socket.socket(socket.AF_UNIX) as slot:
            try:
                slot.bind("\0" + name)
            except OSError as exc:
                if exc.errno == errno.EADDRINUSE:
                    raise ReservationBusy from exc
                raise
            yield
    else:
        yield


_held = threading.local()


@contextmanager
def reserve_files(*paths: Path) -> Iterator[None]:
    """Claim the same locks as the editors without waiting behind a stale multi-path request."""
    # Nested commits keep the outer reservation until history cleanup finishes.
    if not hasattr(_held, "paths"):
        _held.paths = set()
    with ExitStack() as held:
        for path in sorted({p.resolve() for p in paths}):
            lock = file_lock(path)
            if not lock.acquire(blocking=False):
                raise ReservationBusy
            held.callback(lock.release)
            if path not in _held.paths:
                held.enter_context(_process_slot(path))
                _held.paths.add(path)
                held.callback(_held.paths.remove, path)
        yield


@contextmanager
def _protect_copy_source(source: Path) -> Iterator[None]:
    """Hold the Windows sharing restriction across both the snapshot and publication."""
    if sys.platform == "win32":
        # GENERIC_READ, FILE_SHARE_READ, OPEN_EXISTING. A conflicting existing
        # writer fails this open. Later write and delete opens are denied until close.
        handle = _open_file(str(source), 0x80000000, 1, None, 3, 0, None)
        if handle == wintypes.HANDLE(-1).value:
            error = ctypes.WinError(ctypes.get_last_error())
            raise ValueError(
                "Document revision conflict. Cannot protect the source file."
            ) from error
        try:
            yield
        finally:
            _close(handle)
    else:
        yield


def _check_source(source: Path, expected: str | None) -> None:
    try:
        if expected is not None and _digest(source) == expected:
            return
    except OSError as error:
        raise ValueError("Document revision conflict. Cannot read the source file.") from error
    raise ValueError("Document revision conflict. The source file changed.")


def publish_copy(
    source: Path, target: Path, staged: Path, source_digest: str | None, output_digest: str
) -> None:
    """Publish an already staged copy while the caller holds both path reservations."""
    with _protect_copy_source(source):
        _check_source(source, source_digest)
        with file_history.staged(target, staged, exclusive=True):
            publish_exclusive(staged, target)
            if sys.platform != "win32":
                # Linux CI has no mandatory share modes. Detect a write across
                # link(2) and withdraw only an unchanged link to our private stage.
                try:
                    _check_source(source, source_digest)
                except ValueError:
                    _withdraw_copy(staged, target, output_digest)
                    raise


def _withdraw_copy(staged: Path, target: Path, expected: str) -> None:
    def ours(path: Path) -> bool:
        return os.path.samestat(staged.lstat(), path.lstat()) and _digest(staged) == expected

    # Never unlink the public name after an identity check. Move it aside,
    # then inspect the file we actually captured. A concurrent replacement
    # goes back exclusively, or stays recoverable if the name is taken again.
    try:
        if not ours(target):
            return
    except FileNotFoundError:
        return
    fd, name = tempfile.mkstemp(dir=target.parent, prefix=".coscribe-recovery-")
    os.close(fd)
    held = Path(name)
    try:
        os.replace(target, held)
    except OSError:
        held.unlink(missing_ok=True)
        raise
    if not ours(held):
        try:
            os.link(held, target, follow_symlinks=False)
        except OSError as error:
            raise ValueError(
                f"Document revision conflict. Keep the recovered file {held.name}."
            ) from error
    held.unlink()


def publish_file(
    path: Path,
    fill: Callable[[Path], object],
    *,
    expected: bytes | None = None,
    create_only: bool = False,
) -> None:
    """Replace a reserved file as a whole with the draft `fill` writes. A failed draft leaves
    the file as it was. With `expected`, the SHA-256 of the bytes the writer read, refuse if
    the file holds others. With `create_only`, the name must still be absent at publication."""

    def stage(draft: Path) -> None:
        fill(draft)
        if not create_only and path.is_file():
            shutil.copymode(path, draft)

    def check() -> None:
        # Another program does not take the reservation, so look again just before replacing.
        if expected is not None and (not path.is_file() or file_digest(path) != expected):
            raise ValueError(
                f"{path.name} changed while it was being saved. Read it again and retry."
            )

    with reserve_files(path):
        write_atomically(path, stage, create_only=create_only, check=check, primary=True)


def copy_whole(source: Path, target: Path, known: bytes | None) -> str:
    """Copy `source` over `target` and return the SHA-256 both now have. Refuse if the target
    is not the `known` revision the caller read, or if either file changes during the copy."""
    with file_lock(target):
        replaced = file_digest(target) if target.is_file() else None
        if known is not None and replaced != known:
            raise ValueError(
                f"{target.name} changed since this conversation last read or saved it. "
                "Read the current file before replacing it."
            )
        copied = file_digest(source)

        def fill(draft: Path) -> None:
            shutil.copy2(source, draft)
            if file_digest(draft) != copied:
                raise ValueError(f"{source.name} changed while it was being copied. Try again.")

        publish_file(target, fill, expected=replaced, create_only=replaced is None)
    return copied.hex()


def publish_new(path: Path, fill: Callable[[Path], object]) -> Path:
    """Keep a new file under `path`, or under the first of "name (1)", "name (2)" and so on
    that is free, and return where it went. It never replaces a file, even one created since
    the caller looked."""
    draft = path.with_name(f".coscribe-{uuid4().hex}.tmp")
    try:
        fill(draft)
        target, number = path, 0
        while True:
            try:
                publish_exclusive(draft, target)
                return target
            except FileExistsError:
                number += 1
                target = path.with_name(f"{path.stem} ({number}){path.suffix}")
    finally:
        draft.unlink(missing_ok=True)


def file_digest(path: Path) -> bytes:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").digest()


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


def publish_group(files: dict[Path, bytes]) -> None:
    """Save files of one folder together. If one fails, the others go back to what they were."""
    folder = next(iter(files)).parent
    # The rollback ends first, while no other save can claim the files it puts back.
    with reserve_files(*files), ExitStack() as rollback:
        created = not folder.exists()
        folder.mkdir(parents=True, exist_ok=True)
        if created:
            rollback.callback(folder.rmdir)
        # Everything is on the disk before the first file changes, the earlier versions too, so
        # neither the save nor its rollback can run out of room half way.
        with tempfile.TemporaryDirectory(prefix=".coscribe-", dir=folder) as staging:
            stage = Path(staging)
            for i, (path, data) in enumerate(files.items()):
                (stage / f"{i}.new").write_bytes(data)
                if path.exists():
                    shutil.copy2(path, stage / f"{i}.old")
            with ExitStack() as undo:
                for i, path in enumerate(files):
                    old = stage / f"{i}.old"
                    replace_with_retry(stage / f"{i}.new", path)
                    if old.exists():
                        undo.callback(replace_with_retry, old, path)
                    else:
                        undo.callback(path.unlink, missing_ok=True)
                undo.pop_all()
        rollback.pop_all()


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
        with file_lock(files.target), reserve_files(files.target):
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
        with file_lock(files.target), reserve_files(files.target):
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
                    with file_history.staged(files.target, stage):
                        if self._snapshot() != base or _digest(stage) != expected:
                            raise ValueError(self.changed)
                        replace_with_retry(stage, files.target)
                    rollback.pop_all()
                return self._confirm(files)
            finally:
                with suppress(OSError):
                    stage.unlink(missing_ok=True)


def _member(path: Path) -> str | None:
    """A missing file, a file or a directory installed by a single replacement."""
    if path.is_symlink() or getattr(path, "is_junction", lambda: False)():
        raise ValueError("linked group member")
    if not path.exists():
        return None
    if not path.is_dir():
        return _digest(path)
    children = sorted((p.name, _member(p)) for p in path.iterdir())
    return "dir:" + hashlib.sha256(json.dumps(children).encode()).hexdigest()


@dataclass(frozen=True)
class GroupCommit:
    """Install companions before a final output. The output selects the revision on reopen."""

    target: Path
    root: Path
    backup: Path
    allowed: Callable[[Path], bool]

    def _binding(self) -> str:
        return CommitFiles(
            {"root": self.root.resolve(), "backup": self.backup.resolve()}, self.target.resolve()
        ).binding()

    def _path(self, relative: str) -> Path:
        name = Path(relative)
        path = self.root / name
        if not self.allowed(name) or path.resolve() != self.root.resolve() / name:
            raise ValueError("invalid group member")
        return path

    def publish(
        self,
        candidate: Path,
        work: Path,
        paths: list[Path],
        originals: dict[Path, bytes],
        replace: Callable[[Path, Path], None],
        *,
        inputs: tuple[Path, ...] = (),
    ) -> None:
        """Write every backup and the complete intent before the first live replacement."""
        changes = {}
        guards = {str(p.relative_to(self.root)): _member(p) for p in inputs}
        for path in paths:
            relative = path.relative_to(self.root)
            self._path(str(relative))
            old = originals.get(path)
            before = hashlib.sha256(old).hexdigest() if old is not None else None
            after = _member(work / relative)
            if before == after:
                guards[str(relative)] = before
            else:
                changes[str(relative)] = [before, after]
                if old is not None:
                    saved = self.backup / relative
                    saved.parent.mkdir(exist_ok=True)
                    saved.write_bytes(old)
        evidence = {
            "binding": self._binding(),
            "target": [_digest(self.target), _digest(candidate)],
            "changes": changes,
            "inputs": guards,
        }
        marker = self.backup / "intent.json"
        write_atomically(marker, lambda p: p.write_bytes(json.dumps(evidence).encode()))
        try:
            for name, (prior, proposed) in changes.items():
                live = self._path(name)
                if _member(live) != prior:
                    raise ValueError("group member changed before publication")
                if proposed is None:
                    live.unlink()
                else:
                    live.parent.mkdir(exist_ok=True)
                    replace(work / name, live)
            replace(candidate, self.target)
        except BaseException:
            self.reconcile(inputs=inputs)
            self.retire()
            raise
        self.retire()

    def retire(self) -> None:
        """A reader must never see a live intent with only some of its backups."""
        marker = self.backup / "intent.json"
        if marker.exists():
            replace_with_retry(marker, self.backup / "retired.json")
        shutil.rmtree(self.backup, ignore_errors=True)

    def reconcile(self, *, inputs: tuple[Path, ...] = ()) -> None:
        """Verify the entire group before restoring anything. Retain evidence on uncertainty."""
        if self.backup.is_symlink() or self.backup.resolve().parent != self.root.resolve():
            raise ValueError("invalid group backup")
        marker = self.backup / "intent.json"
        retired = not marker.exists()
        if retired:
            marker = self.backup / "retired.json"
        evidence = json.loads(marker.read_bytes())
        if evidence["binding"] != self._binding():
            raise ValueError("different group owner")
        if retired:
            return
        old, new = evidence["target"]
        output = _digest(self.target)
        if output not in (old, new):
            raise ValueError("output changed")
        guards = {str(p.relative_to(self.root)): p for p in inputs}
        for key, expected in evidence["inputs"].items():
            if _member(guards.get(key) or self._path(key)) != expected:
                raise ValueError("group input changed")
        complete, restore = self._restore_plan(evidence)
        if output == new and complete:
            return
        if output != old:
            raise ValueError("incomplete group")
        for live, previous in reversed(restore):
            if previous is not None:
                _restore(live, previous.read_bytes())
            elif live.is_dir():
                # Detach a new snapshot in one rename. A second exit during recursive
                # cleanup can then leave only private files, never a partial live member.
                replace_with_retry(live, self.backup / f".rollback-{live.name}")
            else:
                live.unlink()

    def _restore_plan(
        self, evidence: dict[str, Any]
    ) -> tuple[bool, list[tuple[Path, Path | None]]]:
        restore = []
        complete = True
        for key, (before, after) in evidence["changes"].items():
            if key in evidence["inputs"]:
                raise ValueError("read-only group input")
            live = self._path(key)
            saved = self.backup / key
            current = _member(live)
            if current not in (before, after):
                raise ValueError("group member changed")
            if before is not None and (
                saved.resolve() != self.backup.resolve() / key or _member(saved) != before
            ):
                raise ValueError("backup changed")
            complete &= current == after
            if current != before:
                restore.append((live, saved if before is not None else None))
        return complete, restore

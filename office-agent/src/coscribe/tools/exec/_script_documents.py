"""Existing workspace documents during an ordinary RunPython or RunNode call."""

from __future__ import annotations

import hashlib
import os
import stat
from collections.abc import Iterator
from contextlib import ExitStack
from pathlib import Path

from . import _appcontainer
from .isolation import IsolationRefused

_DOCUMENTS = {".xlsx", ".pptx", ".docx", ".pdf"}
_HINT = (
    "Existing workspace Office and PDF files are read-only during this script. "
    "For an Office edit give the file path and scope. For a PDF use EditPdf. "
    "You can also write a new file."
)


def _fail(error: OSError) -> None:
    raise error


def _documents(root: Path) -> Iterator[Path]:
    # The UI's output scan omits hidden files and stops at 5,000 entries.
    for folder, dirs, files in os.walk(root, onerror=_fail):
        base = Path(folder)
        # Do not follow junctions into other trees or cycles on Windows Python 3.11.
        dirs[:] = [d for d in dirs if not _linked_folder(base / d)]
        for name in files:
            path = base / name
            if path.suffix.lower() in _DOCUMENTS:
                yield path


def _linked_folder(path: Path) -> bool:
    info = path.lstat()
    return stat.S_ISLNK(info.st_mode) or getattr(info, "st_reparse_tag", 0) == 0xA0000003


def _regular_file(path: Path, root: Path) -> Path:
    # A directory can have become a link while an unrestricted script ran.
    try:
        target = path.resolve(strict=True)
    except RuntimeError as exc:
        raise OSError("Cannot resolve workspace document") from exc
    if not target.is_relative_to(root) or not stat.S_ISREG(target.stat().st_mode):
        raise OSError(f"Expected a regular workspace file: {path.name}")
    return target


def _digest(path: Path) -> bytes:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").digest()


class ScriptDocuments:
    def __init__(self, root: Path) -> None:
        self.root = root.resolve()
        self.before: dict[Path, bytes] = {}
        self.protected = False
        self.changed: list[str] = []

    def prepare(self, stack: ExitStack, isolated: bool) -> int | None:
        try:
            for path in _documents(self.root):
                target = _regular_file(path, self.root)
                if isolated:
                    stack.enter_context(_appcontainer.share_read_only(str(target)))
                    self.protected = True
                else:
                    self.before[path] = _digest(target)
        except OSError as exc:
            raise IsolationRefused(
                f"Could not check existing workspace documents before launch: {exc}. {_HINT}"
            ) from exc
        if self.protected:
            # The job must close before the handles, including after a background handoff.
            return stack.enter_context(_appcontainer.edit_job())
        return None

    def finish(self) -> None:
        for path, digest in self.before.items():
            try:
                if _digest(_regular_file(path, self.root)) == digest:
                    continue
            except OSError:
                # A removed or unreadable document cannot count as unchanged.
                pass
            self.changed.append(path.relative_to(self.root).as_posix())
        self.changed.sort()

    def hint(self, stderr: str) -> str:
        if self.protected and any(
            token in stderr
            for token in ("PermissionError", "EBUSY", "EACCES", "EPERM", "WinError 32")
        ):
            return "\n[coscribe] " + _HINT
        return ""

    def report(self, result: dict[str, object]) -> dict[str, object]:
        if self.changed:
            result["receipt"] = {"outcome": "unverified", "unverified": self.changed}
        return result

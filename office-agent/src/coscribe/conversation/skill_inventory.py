"""Workspace skill files and the directories eligible for discovery (0109)."""

from __future__ import annotations

import hashlib
import os
import stat
from collections import Counter
from collections.abc import Callable
from contextvars import ContextVar
from dataclasses import dataclass, field
from pathlib import Path

from ..tools import WorkspaceScope
from .workspace_permissions import WorkspacePermissions

_checking = ContextVar("checking_skill_reference", default=False)


def _target(
    scope: WorkspaceScope, path: Path, rules: Callable[[], list[WorkspacePermissions]]
) -> Path:
    resolved = path.resolve(strict=True)
    if not resolved.is_relative_to(scope.root):
        raise PermissionError
    if resolved == path:
        return resolved
    # A read check can itself ask for the folder's current settings.
    if _checking.get():
        raise PermissionError
    token = _checking.set(True)
    try:
        if scope.resolve(str(path)) != resolved or any(rule.reading(str(path)) for rule in rules()):
            raise PermissionError
        return resolved
    finally:
        _checking.reset(token)


def _walk(entry: Path, check: Callable[[Path], Path], root: Path, limit: int) -> dict[Path, Path]:
    """Keep each logical name, even when two branches share a directory."""
    found: dict[Path, Path] = {}
    pending = [(entry, frozenset({root}))]
    visits: Counter[Path] = Counter()
    while pending:
        path, parents = pending.pop()
        target = check(path)
        mode = target.stat().st_mode
        if stat.S_ISREG(mode):
            found[path] = target
        elif stat.S_ISDIR(mode):
            # Bound repeated expansion without limiting distinct directories.
            visits[target] += 1
            if target in parents or visits[target] > limit:
                raise ValueError
            pending.extend((path / child.name, parents | {target}) for child in target.iterdir())
        else:
            raise ValueError
    return found


def inventory(
    folder: Path,
    skills: Path,
    rules: Callable[[], list[WorkspacePermissions]],
    limit: int,
    roots: dict[Path, Path] | None = None,
) -> tuple[dict[Path, Path], frozenset[str]]:
    """Only complete, checked directories go to discovery. Never create a root."""
    files: dict[Path, Path] = {}
    entries: set[str] = set()
    try:
        scope = WorkspaceScope(folder, create_root=False)

        def check(path: Path) -> Path:
            target = _target(scope, path, rules)
            if roots is not None and path.parent == skills:
                roots[path] = target
            return target

        root = check(skills)
        names = sorted(child.name for child in root.iterdir())
    except (OSError, RuntimeError, ValueError):
        return {}, frozenset()
    for name in names:
        try:
            entry = skills / name
            files.update(_walk(entry, check, root, limit))
            entries.add(name)
        except (OSError, RuntimeError, ValueError):
            continue
    return files, frozenset(entries)


@dataclass
class Discovery:
    """Discovery can request only files in this snapshot, under the same checks."""

    folder: Path
    files: dict[Path, Path]
    roots: dict[Path, Path]
    rules: Callable[[], list[WorkspacePermissions]] = field(compare=False)
    expected: dict[Path, tuple[bytes, bytes]] = field(default_factory=dict)

    def record(self, path: Path, kind: bytes, data: bytes) -> None:
        self.expected[path] = (kind, hashlib.sha256(data).digest() if kind == b"bytes" else data)

    def read(self, path: Path) -> bytes:
        target = self.files.get(path)
        if target is None:
            raise PermissionError
        scope = WorkspaceScope(self.folder, create_root=False)
        entry = next((root for root in path.parents if root in self.roots), None)
        if entry is None or _target(scope, entry, self.rules) != self.roots[entry]:
            raise PermissionError
        if _target(scope, path, self.rules) != target:
            raise PermissionError
        # Only labels of omitted skills may come from beyond the counted files.
        kind, expected = self.expected.get(path, (b"label", b""))
        if kind not in (b"bytes", b"stat", b"label"):
            raise PermissionError
        before = target.lstat()
        if not stat.S_ISREG(before.st_mode):
            raise PermissionError
        with target.open("rb") as stream:
            if not os.path.samestat(before, os.fstat(stream.fileno())):
                raise PermissionError
            data = stream.read()
            after = os.fstat(stream.fileno())
        if kind == b"bytes" and hashlib.sha256(data).digest() != expected:
            raise PermissionError
        if kind == b"stat" and any(
            f"{info.st_size}:{info.st_mtime_ns}".encode() != expected for info in (before, after)
        ):
            raise PermissionError
        return data

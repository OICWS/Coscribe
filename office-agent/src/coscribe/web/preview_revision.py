"""Bind the Office preview to its source before a later chat message can name it."""

from __future__ import annotations

import hashlib
import os
from collections.abc import Callable
from pathlib import Path
from typing import Any


def _stamp(stat: os.stat_result) -> str:
    return f'"{stat.st_size:x}-{stat.st_mtime_ns:x}-{stat.st_ctime_ns:x}-{stat.st_ino:x}"'


def preview_version(path: Path) -> str:
    return _stamp(path.stat())


def _source_digest(path: Path, version: str) -> str | None:
    """A replacement during the read must never lend its digest to an older preview."""
    with path.open("rb") as stream:
        if _stamp(os.fstat(stream.fileno())) != version:
            return None
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
        if _stamp(os.fstat(stream.fileno())) != version:
            return None
    return digest


def read_preview(
    reader: Callable[..., dict[str, Any] | None],
    path: Path,
    *args: Any,
    check_source: Callable[[], None] | None = None,
) -> dict[str, Any] | None:
    if check_source:
        check_source()
    version = preview_version(path)
    result = reader(path, *args)
    if result is None:
        return None
    if check_source:
        check_source()
    digest = _source_digest(path, version)
    if not digest:
        raise ValueError("File changed during preview.")
    return {**result, "fileRevision": digest}

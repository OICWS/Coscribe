"""Reading and replacing the app's own state files (JSON records under the state folder).

A store that changes a record reads it first. Taking a file it could not read for an empty one
would then write the empty one over what the person had, so `read_state(changing=True)` tells
the three cases apart: no file yet, a file that can't be read now, and a damaged one."""

from __future__ import annotations

import contextlib
import glob
import hashlib
import json
import logging
import os
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, TypeVar, overload
from uuid import uuid4

logger = logging.getLogger(__name__)

_T = TypeVar("_T")


class StateUnreadable(OSError):
    """A state file is there but can't be read now, so nothing was written over it."""


class UnreadableChat(ValueError):
    """One chat's message file is missing or damaged. Never use a partial history."""


def _unreadable(path: Path) -> StateUnreadable:
    return StateUnreadable(
        f"Coscribe couldn't read {path.name} just now, so it left it as it is. Try again."
    )


def _with_retry(call: Callable[[], _T], attempts: int, delay: float) -> _T:
    for attempt in range(attempts):
        try:
            return call()
        except PermissionError:
            if sys.platform != "win32" or attempt == attempts - 1:
                raise
            time.sleep(delay * (attempt + 1))
    raise AssertionError("unreachable")


def replace_with_retry(src: Path, dst: Path, *, attempts: int = 5, delay: float = 0.02) -> None:
    """``os.replace`` that waits out a Windows virus scanner or indexer holding the
    target for a few milliseconds; it raises ``PermissionError`` there even though the
    caller holds the file lock. Other platforms get the plain call."""
    _with_retry(lambda: os.replace(src, dst), attempts, delay)


def read_text_with_retry(path: Path, *, attempts: int = 5, delay: float = 0.02) -> str:
    """``read_text`` that waits out a writer's ``os.replace`` of the same file: Windows refuses
    to open a file while it is being replaced. Other platforms get the plain call."""
    return _with_retry(lambda: path.read_text(encoding="utf-8"), attempts, delay)


def read_bytes_with_retry(path: Path, *, attempts: int = 5, delay: float = 0.02) -> bytes:
    """`read_text_with_retry` for a file that may not be text."""
    return _with_retry(path.read_bytes, attempts, delay)


@overload
def read_state(
    path: Path, kind: type[dict[Any, Any]], *, changing: bool = False
) -> dict[str, Any]: ...
@overload
def read_state(path: Path, kind: type[list[Any]], *, changing: bool = False) -> list[Any]: ...
def read_state(path: Path, kind: type[Any], *, changing: bool = False) -> Any:
    """The JSON object or list in `path`, empty when there is no file. A file that can't be read
    or is damaged reads as empty too, unless the caller is `changing` it: then the first raises
    `StateUnreadable`, and the second is kept beside it by `keep_damaged` before it is replaced."""
    try:
        data = json.loads(read_text_with_retry(path).removeprefix("\ufeff"))
        if isinstance(data, kind):
            return data
    except FileNotFoundError:
        return kind()
    except OSError as error:
        if changing:
            raise _unreadable(path) from error
        return kind()
    except (ValueError, RecursionError):
        pass
    if changing:
        keep_damaged(path)
    return kind()


def keep_damaged(path: Path) -> None:
    """Copy a damaged state file beside itself, once for each content, so the file that replaces
    it loses nothing. Raises `StateUnreadable` when it can't, and then the file must stay."""
    try:
        content = path.read_bytes()
        copy = path.with_name(f"{path.name}.damaged-{hashlib.sha256(content).hexdigest()[:8]}")
        if copy.exists():
            return
        # It may hold what the original's permissions protected.
        _write_whole(copy, content, private=True)
    except OSError as error:
        raise _unreadable(path) from error
    logger.warning("%s is damaged; a copy is kept as %s", path, copy.name)


def forget_state(path: Path) -> None:
    """Remove a record with what it belonged to, and the damaged copies kept of it."""
    path.unlink(missing_ok=True)
    for copy in path.parent.glob(f"{glob.escape(path.name)}.damaged-*"):
        copy.unlink(missing_ok=True)


def write_state(
    path: Path, data: object, *, indent: int | None = None, private: bool = False
) -> None:
    """Replace `path` whole: a write that fails half way leaves the old file and no other.
    `private` is for a file that can hold a secret: only the person's account may read it."""
    write_state_text(path, json.dumps(data, ensure_ascii=False, indent=indent), private=private)


def write_state_text(path: Path, text: str, *, private: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    _write_whole(path, text.encode("utf-8"), private=private)


def _write_whole(path: Path, content: bytes, *, private: bool) -> None:
    # A name of its own for each write, so two at once never share a half-written file.
    tmp = path.with_name(f".coscribe-{uuid4().hex}.tmp")
    try:
        tmp.touch()
        if private:
            with contextlib.suppress(OSError):
                tmp.chmod(0o600)
        tmp.write_bytes(content)
        replace_with_retry(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)

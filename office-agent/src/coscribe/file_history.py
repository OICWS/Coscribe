"""The request that owns a chat's file operations and approved tool receipts."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class FileRequest:
    """A chat owns its children even when they finish during another turn."""

    state: Path
    chat: str
    key: str

    @contextmanager
    def bind(self) -> Iterator[None]:
        token = current_request.set(self)
        try:
            yield
        finally:
            current_request.reset(token)


current_request: ContextVar[FileRequest | None] = ContextVar("file_request", default=None)

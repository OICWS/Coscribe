"""A run shares one stop signal. Only the task that saw a warning owns its evidence."""

from __future__ import annotations

import re
from contextvars import ContextVar
from dataclasses import dataclass
from threading import Event

# OpenCode also prints token counts, timestamps and costs, which can look like HTTP codes.
_WARNING = re.compile(
    rb"quota|billing|insufficient[ _-]balance|too many requests|rate[ _-]?limit(?:ed| exceeded)|"
    rb'(?:"(?:status(?:Code|_code)?|code)"\s*:\s*|(?<!": )(?<![\w.:]))'
    rb"(?P<status>402|429)(?!\w|\.\d)",
    re.I,
)


@dataclass
class Limit:
    stopped: Event
    warning: str | None = None

    def is_stopped(self) -> bool:
        return self.stopped.is_set()

    def model_error(self, error: BaseException) -> None:
        status = getattr(error, "status_code", None)
        self.observe(f"{status} {error}".encode(), "model")

    def observe(self, data: bytes, source: str) -> bool:
        match = _WARNING.search(data)
        if not match:
            return False
        # Never copy arbitrary stderr (possibly credentials) into the result.
        status = match.group("status")
        reason = f"HTTP {status.decode()}" if status else match.group().decode().lower()
        self.warning = f"{source}: {reason} warning"
        self.stopped.set()
        return True


CURRENT: ContextVar[Limit | None] = ContextVar("eval_limit", default=None)

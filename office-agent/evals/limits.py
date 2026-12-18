"""A run shares one stop signal. Only the task that saw a warning owns its evidence."""

from __future__ import annotations

import re
from contextvars import ContextVar
from dataclasses import dataclass
from threading import Event

# OpenCode also prints token counts, timestamps and costs, any of which can contain 429.
_WARNING = re.compile(
    rb"quota|billing|too many requests|rate[ _-]?limit(?:ed| exceeded)|"
    rb'(?:"(?:status(?:Code|_code)?|code)"\s*:\s*|(?<!": )(?<![\w.:]))429(?!\w|\.\d)',
    re.I,
)


@dataclass
class Limit:
    stopped: Event
    warning: str | None = None

    def observe(self, data: bytes, source: str) -> bool:
        match = _WARNING.search(data)
        if not match:
            return False
        # Never copy arbitrary stderr (possibly credentials) into the result.
        reason = match.group().decode().lower()
        if reason.endswith("429"):
            reason = "HTTP 429"
        self.warning = f"{source}: {reason} warning"
        self.stopped.set()
        return True


CURRENT: ContextVar[Limit | None] = ContextVar("eval_limit", default=None)

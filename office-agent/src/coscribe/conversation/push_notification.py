"""PushNotification: the model tells the person something on their desktop, the way a scheduled
run's end does, when the person may have looked away from a long task. The server owns where a
notification goes, so it comes in as `send`; the CLI has none and gets no tool."""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

from ..runtime import tool_metadata

_LONGEST = 180
# A conversation that notifies more often than this is narrating, not asking for attention.
_APART_SECONDS = 60.0

Send = Callable[[str, str], bool]
"""(thread_id, message) -> whether anything was there to show it (the desktop app)."""


def build_push_notification_tools(
    send: Send, thread_id: str, clock: Callable[[], float] = time.monotonic
) -> list[Callable[..., Any]]:
    last: list[float] = []

    def push_notification(message: str) -> dict[str, Any]:
        """Show the user a desktop notification that opens this conversation. Use it only when
        the user may have stopped watching and needs to know now: a long task they started has
        finished, or it can't go on without them. Not for progress, not for a short reply they
        are reading as it comes, and never in place of the reply itself. The user's
        notification setting may hide it.

        Returns `sent`: false when nothing could show it (no desktop app is open, or a
        notification went out less than a minute ago); say it in the reply instead.

        Args:
            message: one sentence the user reads on its own, at most 180 characters
                ("The Q3 deck is ready: 14 slides, checked.")
        """
        text = " ".join(message.split())
        if not text:
            raise ValueError("Write the message to show.")
        if len(text) > _LONGEST:
            raise ValueError(f"Keep the message to {_LONGEST} characters; it is {len(text)}.")
        now = clock()
        if last and now - last[0] < _APART_SECONDS:
            return {"sent": False, "why": "a notification went out less than a minute ago"}
        if not send(thread_id, text):
            return {"sent": False, "why": "no desktop app is open to show it"}
        last[:] = [now]
        return {"sent": True}

    return [
        tool_metadata(
            push_notification, name="PushNotification", risk_category="READ", category="notify"
        )
    ]

"""The lock a conversation's turns take, which also reports when a turn
starts and ends -- the desktop app saves a download from the
conversation's browser tab without asking only while one is under way."""

from __future__ import annotations

import asyncio
import contextlib
import time
from collections.abc import Awaitable, Callable
from typing import Literal


class TurnLock(asyncio.Lock):
    def __init__(self, on_change: Callable[[bool], None]) -> None:
        super().__init__()
        self._on_change = on_change
        self.closing = False
        # When the turn holding the lock took it, in ms since the epoch.
        self.turn_started_at: float | None = None

    @property
    def active(self) -> bool:
        """A pending admission check holds the mutex but has no turn to report."""
        return self.turn_started_at is not None

    def _start(self) -> None:
        self.turn_started_at = time.time() * 1000
        self._on_change(True)

    async def acquire(self) -> Literal[True]:
        await super().acquire()
        if self.closing:
            super().release()
            raise ValueError("Conversation is closing")
        self._start()
        return True

    async def try_acquire_if(self, ready: Callable[[], Awaitable[bool]]) -> bool:
        """Check under the mutex and keep it for a turn only on success."""
        # A tab can be queued even when locked() is false. The poller must not
        # wait behind it, but the checkpoint read itself needs time to finish.
        try:
            async with asyncio.timeout(0):
                await super().acquire()
        except TimeoutError:
            return False
        try:
            if self.closing or not await ready() or self.closing:
                return False
            self._start()
            return True
        finally:
            if not self.active:
                super().release()

    def release(self) -> None:
        self.turn_started_at = None
        super().release()
        self._on_change(False)

    async def wait_released(self, timeout: float) -> None:
        """Returns once no turn holds the lock, or after `timeout` seconds."""
        with contextlib.suppress(TimeoutError):
            # Waiting for a cancelled wake check to finish starts no turn.
            await asyncio.wait_for(super().acquire(), timeout)
            super().release()

"""Run session-start hooks without tying conversation history to their latency."""

from __future__ import annotations

import asyncio
from collections.abc import Callable

from ..runtime import run_hook


class SessionStartHooks:
    def __init__(self, commands: list[str]) -> None:
        self._commands = commands
        self._pending: dict[str, asyncio.Task[None]] = {}

    def _run(self, thread_id: str) -> None:
        payload = {"event": "SessionStart", "agent_name": "coordinator", "thread_id": thread_id}
        for command in self._commands:
            run_hook(command, payload)

    def start(self, thread_id: str, track: Callable[[asyncio.Task[None]], None]) -> None:
        if self._commands:
            task = asyncio.create_task(asyncio.to_thread(self._run, thread_id))
            self._pending[thread_id] = task
            track(task)

    async def wait(self, thread_id: str) -> None:
        task = self._pending.get(thread_id)
        if task is not None:
            await asyncio.shield(task)
            if self._pending.get(thread_id) is task:
                self._pending.pop(thread_id, None)

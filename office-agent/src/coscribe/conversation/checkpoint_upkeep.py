"""Keeps a conversation's checkpoint store from growing with every step (Bug 51)."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from ..runtime_lg import CheckpointConversations
from ..tools import SCHEDULED_THREAD_PREFIX

logger = logging.getLogger(__name__)


class CheckpointUpkeep:
    def __init__(self, checkpointer: Any, thread_id: str) -> None:
        self._checkpointer = checkpointer
        self._thread_id = thread_id
        self._task: asyncio.Task[None] | None = None

    def after_turn(self) -> None:
        # Scheduled and workflow runs retry from older checkpoints; only a chat prunes.
        if self._thread_id.startswith(SCHEDULED_THREAD_PREFIX):
            return
        if self._task is not None and not self._task.done():
            return
        self._task = asyncio.get_running_loop().create_task(self._prune())

    async def _prune(self) -> None:
        try:
            await CheckpointConversations.prune(self._checkpointer, self._thread_id)
        except Exception:  # noqa: BLE001 -- storage upkeep never fails the conversation
            logger.warning("Could not prune old checkpoints of %s", self._thread_id, exc_info=True)

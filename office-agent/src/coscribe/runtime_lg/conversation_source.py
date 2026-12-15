"""Read the transcript and tool outcomes of a single checkpoint without running the graph."""

from __future__ import annotations

from dataclasses import dataclass
from functools import cached_property
from typing import Any

from ..tools import SCHEDULED_THREAD_PREFIX, ConversationTranscript
from .messages import extract_text, serialize_history_for_ws_lg, strip_mode_note


@dataclass(frozen=True)
class Transcript:
    """One epoch. Only the owning conversation sees the tool results and raw messages."""

    messages: list[Any]
    updated_at: str | None = None

    @cached_property
    def entries(self) -> list[dict[str, Any]]:
        """Replay in order, including each completed tool outcome at its call site."""
        # Pending calls have no result. Preserve the existing replay rules for errors,
        # renamed tools and compaction without serializing every thread for the sidebar.
        return serialize_history_for_ws_lg(self.messages)

    @property
    def preview(self) -> str:
        for message in self.messages:
            if getattr(message, "type", None) != "human":
                continue
            text = extract_text(message.content)
            if message.additional_kwargs.get("lc_source") == "summarization" or text.startswith(
                "[Earlier conversation compacted to save context.]"
            ):
                continue
            return strip_mode_note(text)
        return ""


class CheckpointConversations:
    def __init__(self, checkpointer: Any) -> None:
        self._checkpointer = checkpointer

    async def thread_ids(self) -> list[str]:
        # Same setup the sidebar listing does: a fresh database has no tables yet.
        await self._checkpointer.setup()
        cursor = await self._checkpointer.conn.execute(
            "SELECT DISTINCT thread_id FROM checkpoints ORDER BY thread_id"
        )
        ids = [row[0] for row in await cursor.fetchall()]
        return [i for i in ids if isinstance(i, str) and not i.startswith(SCHEDULED_THREAD_PREFIX)]

    @staticmethod
    def from_snapshot(snapshot: Any) -> Transcript:
        return Transcript(list((snapshot.values or {}).get("messages", [])))

    @classmethod
    async def current(cls, graph: Any, config: dict[str, Any]) -> Transcript:
        """Use the conversation's existing graph reader, including its pending writes."""
        return cls.from_snapshot(await graph.aget_state(config))

    async def read(self, thread_id: str) -> Transcript | None:
        """Read a stored thread without opening a session or constructing a graph."""
        checkpoint = await self._checkpointer.aget_tuple({"configurable": {"thread_id": thread_id}})
        if checkpoint is None:
            return None
        data = checkpoint.checkpoint
        return Transcript(list(data["channel_values"].get("messages", [])), data.get("ts"))

    async def transcript(self, thread_id: str) -> ConversationTranscript | None:
        """Keep the text-only view used when a different conversation reads this thread."""
        view = await self.read(thread_id)
        if view is None:
            return None
        messages = []
        for message in view.messages:
            if message.type not in ("human", "ai"):
                continue
            text = extract_text(message.content)
            if message.type == "human":
                text = strip_mode_note(text)
            if text.strip():
                messages.append(("user" if message.type == "human" else "assistant", text))
        return ConversationTranscript(updated_at=view.updated_at or "", messages=messages)

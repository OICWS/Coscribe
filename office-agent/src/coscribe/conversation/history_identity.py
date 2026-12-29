"""Grant-filtered view identity and the prefix proof for a user's saved receipt."""

from __future__ import annotations

import hashlib
import json
from typing import Any, NamedTuple

from ..runtime_lg import chat_turn


def fingerprint(entry: dict[str, Any]) -> bytes:
    return hashlib.sha256(json.dumps(entry, sort_keys=True).encode()).digest()


class HistoryView(NamedTuple):
    checkpoint: str | None
    ids: tuple[str, ...]
    users: tuple[str | None, ...]
    content: tuple[bytes, ...]

    @classmethod
    def capture(cls, page: chat_turn.HistoryPage, entries: list[dict[str, Any]]) -> HistoryView:
        # Withheld placeholders occupy a position but must never confer an identity.
        users = [e for e in entries if e["kind"] == "user"]
        return cls(
            (page.cursor or {}).get("configurable", {}).get("checkpoint_id"),
            tuple(m.id for m in page.transcript.messages),
            tuple(e.get("message_id") for e in users),
            tuple(fingerprint(user) for user in users),
        )

    def matches_saved(
        self, before: HistoryView | None, message_id: str, cut: int | None
    ) -> bool | None:
        """None refuses the receipt; False asks for a fresh replay of a changed prefix."""
        if not self.checkpoint or (before and message_id in before.ids):
            return None
        # Concurrent append or compaction can change the authorised prefix
        # even when the new input identity is unambiguous.
        expected = before.content[:cut] if before else ()
        return self.users[-1:] == (message_id,) and self.content[:-1] == expected

"""One durable intent per authorized call. Never hold a SQLite lock across tool execution."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..file_history import current_request


def _open(path: Path) -> sqlite3.Connection:
    db = sqlite3.connect(path)
    db.execute(
        "CREATE TABLE IF NOT EXISTS effects "
        "(id TEXT PRIMARY KEY, thread TEXT NOT NULL, result TEXT)"
    )
    return db


def delete_effects(state: Path, thread: str) -> None:
    """Forget both pending calls and recorded replies when their chat is removed."""
    path = state / "effects.sqlite"
    if path.exists():
        with closing(_open(path)) as db, db:
            db.execute("DELETE FROM effects WHERE thread=?", (thread,))


def recorded_replies(state: Path) -> Iterator[str]:
    path = state / "effects.sqlite"
    if path.exists():
        with closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)) as db:
            for (reply,) in db.execute("SELECT result FROM effects WHERE result IS NOT NULL"):
                yield reply


@dataclass(frozen=True)
class Effect:
    path: Path
    key: str
    acquired: bool
    result: str | None

    @classmethod
    def claim(
        cls,
        state: Path,
        thread: str,
        call_id: str,
        name: str,
        arguments: dict[str, Any],
        *,
        reply_id: str | None = None,
    ) -> Effect:
        if not thread or not call_id:
            raise ValueError("An effect needs a conversation or job and a tool call ID")
        owner = current_request.get()
        fields: list[object] = [thread, call_id, name, arguments]
        if owner is not None:
            fields.extend([owner.chat, owner.key, reply_id])
        identity = json.dumps(
            fields,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )
        key = hashlib.sha256(identity.encode()).hexdigest()
        state.mkdir(parents=True, exist_ok=True)
        path = state / "effects.sqlite"
        with closing(_open(path)) as db, db:
            inserted = db.execute(
                "INSERT INTO effects(id, thread) VALUES (?, ?) ON CONFLICT(id) DO NOTHING",
                (key, owner.chat if owner else thread),
            )
            (result,) = db.execute("SELECT result FROM effects WHERE id=?", (key,)).fetchone()
            return cls(path, key, inserted.rowcount == 1, result)

    def complete(self, result: str) -> None:
        if not self.acquired:
            raise ValueError("Only the owner can record an effect")
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute(
                "UPDATE effects SET result=? WHERE id=? AND result IS NULL", (result, self.key)
            )

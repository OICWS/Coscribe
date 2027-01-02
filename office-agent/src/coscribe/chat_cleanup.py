"""Deletion receipts live in the transaction that removes the chat."""

from __future__ import annotations

import json
import re
import sqlite3
import time
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

SCHEMA = """CREATE TABLE IF NOT EXISTS chat_cleanup(
chat TEXT, generation TEXT, workspace TEXT, artifacts TEXT, created REAL, step INTEGER,
PRIMARY KEY(chat,generation));"""


def database(root: Path) -> Path:
    return root.resolve() / "chats" / "runtime_lg_checkpoints.sqlite"


def stamp(db: sqlite3.Connection, chat: str) -> tuple[str, str] | None:
    row = db.execute(
        "SELECT name,checkpoint_id FROM files JOIN checkpoints ON thread=thread_id "
        "WHERE thread=? AND checkpoint_ns='' ORDER BY checkpoint_id DESC LIMIT 1",
        (chat,),
    ).fetchone()
    if (
        not row
        or not isinstance(row[0], str)
        or not re.fullmatch(r"[\w-]+-[a-f0-9]{32}\.jsonl", row[0] or "")
    ):
        return None
    return row[0], row[1]


def generation(root: Path, chat: str, checkpoint: str | None = None) -> str | None:
    path = database(root)
    if not path.is_file() or path.resolve() != path:
        return None
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        found = stamp(db, chat)
        return found[0] if found and (checkpoint is None or checkpoint == found[1]) else None


@dataclass(frozen=True)
class Receipt:
    chat: str
    generation: str
    workspace: str
    artifacts: str
    step: int = 0

    def valid(self) -> bool:
        return bool(
            self.workspace
            and self.step in range(4)
            and isinstance(self.generation, str)
            and re.fullmatch(r"[\w-]+-[a-f0-9]{32}\.jsonl", self.generation)
        )

    def record(self, db: sqlite3.Connection, chat: str, checkpoint: str) -> None:
        if chat != self.chat or stamp(db, chat) != (self.generation, checkpoint):
            raise OSError("Conversation changed")
        db.execute(
            "INSERT INTO chat_cleanup VALUES(?,?,?,?,?,0)",
            (chat, self.generation, self.workspace, self.artifacts, time.time()),
        )

    def advance(self, db: sqlite3.Connection, step: int, *, done: bool = False) -> None:
        with db:
            if done:
                db.execute(
                    "DELETE FROM chat_cleanup WHERE chat=? AND generation=?",
                    (self.chat, self.generation),
                )
            else:
                db.execute(
                    "UPDATE chat_cleanup SET step=? WHERE chat=? AND generation=?",
                    (step, self.chat, self.generation),
                )

    def digests(self) -> dict[str, str | None]:
        values = json.loads(self.artifacts)
        if not isinstance(values, dict):
            raise ValueError("Unverified registrations")
        return {
            key: value if isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value) else None
            for key, value in values.items()
        }


def pending(root: Path) -> list[Receipt]:
    path = database(root)
    if not path.is_file() or path.resolve() != path:
        return []
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        if not db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='chat_cleanup'"
        ).fetchone():
            return []
        return [
            Receipt(*r)
            for r in db.execute("SELECT chat,generation,workspace,artifacts,step FROM chat_cleanup")
        ]

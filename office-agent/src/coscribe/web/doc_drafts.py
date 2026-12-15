"""Private Doc and Slides edits. Reading or keeping a draft never publishes it to the shared file."""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

from .schemas import DocDraftSave, SlideDraftSave


def _binding(file: Path) -> str:
    # Only the path already resolved by the current workspace grant may select a draft.
    return hashlib.sha256(os.fsencode(os.path.normcase(file))).hexdigest()


def read_drafts(db: Path, file: Path) -> list[dict[str, Any]]:
    if not db.is_file():
        return []
    with closing(sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True)) as conn:
        rows = conn.execute(
            "SELECT payload FROM drafts WHERE binding = ? AND payload IS NOT NULL ORDER BY rowid",
            (_binding(file),),
        )
        return [json.loads(payload) for (payload,) in rows]


def store_draft(db: Path, file: Path, body: DocDraftSave | SlideDraftSave) -> bool:
    # A discard or save acknowledgement keeps only a sequence fence. An older queued
    # PUT cannot revive it, nor can a late acknowledgement erase the next keystroke.
    payload = (
        body.model_dump_json(exclude={"path"}, exclude_none=True, by_alias=True)
        if body.edits
        else None
    )
    # A replacement carries both the original and the new text of a Doc (5 MB each).
    if payload and len(payload.encode()) > 16 * 1024 * 1024:
        raise ValueError("draft too large")
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute(
            """CREATE TABLE IF NOT EXISTS drafts (
                   binding TEXT, id TEXT, sequence INTEGER, payload TEXT,
                   PRIMARY KEY (binding, id)
               )"""
        )
        cursor = conn.execute(
            """INSERT INTO drafts VALUES (?, ?, ?, ?)
               ON CONFLICT(binding, id) DO UPDATE SET
                   sequence = excluded.sequence, payload = excluded.payload
               WHERE excluded.sequence > drafts.sequence
                  OR (excluded.sequence = drafts.sequence AND excluded.payload IS NULL)""",
            (_binding(file), str(body.id), body.sequence, payload),
        )
        return cursor.rowcount == 1

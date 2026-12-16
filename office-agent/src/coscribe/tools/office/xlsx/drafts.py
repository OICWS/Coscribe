"""Private WriteCells conflicts. A review is a read, never a scheduled retry."""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from contextlib import closing
from datetime import date, time
from pathlib import Path
from typing import Any
from uuid import uuid4

from ....thread_paths import thread_file
from ..._file_locks import file_lock
from ..._revisions import _digest
from ..._workspace import WorkspaceScope
from .toolkit import SpreadsheetToolkit


class CellDraftChanged(ValueError):
    pass


def _binding(path: Path) -> str:
    return hashlib.sha256(os.fsencode(os.path.normcase(path))).hexdigest()


class CellDrafts:
    Changed = CellDraftChanged

    def __init__(self, state: Path, thread: str) -> None:
        owner = hashlib.sha256(thread.encode()).hexdigest()
        self.db = thread_file(state, owner, ".cell-drafts.sqlite3")

    def keep(self, path: Path, base: bytes, arguments: dict[str, Any]) -> None:
        # Never let the stored arguments select a different destination on replay.
        values = {k: arguments[k] for k in ("blocks", "styles", "overwrite") if k in arguments}
        self.db.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS drafts (
                id TEXT PRIMARY KEY, binding TEXT, base TEXT, payload TEXT, reviewed TEXT
            )""")
            db.execute(
                "INSERT INTO drafts VALUES (?,?,?,?,NULL)",
                (uuid4().hex, _binding(path), base.hex(), json.dumps(values)),
            )

    def recover(
        self, scope: WorkspaceScope, name: str, *, apply: tuple[str, str] | None = None
    ) -> dict[str, Any]:
        path = scope.resolve(name, write=True)
        if path.suffix.lower() != ".xlsx" or not path.is_file() or not self.db.is_file():
            raise FileNotFoundError
        toolkit = SpreadsheetToolkit(
            scope.root, extra_readable=scope.extra_readable, extra_writable=scope.extra_writable
        )
        binding = _binding(path)
        with file_lock(path), closing(sqlite3.connect(self.db)) as db, db:
            if apply is None:
                rows = db.execute(
                    "SELECT id,base,payload FROM drafts WHERE binding = ? ORDER BY rowid",
                    (binding,),
                ).fetchall()
                if not rows:
                    raise FileNotFoundError
                current = _digest(path)
                workbook = toolkit.read_xlsx(str(path))
                if _digest(path) != current:
                    raise CellDraftChanged
                drafts = [
                    {"id": key, "base": base, "arguments": json.loads(payload)}
                    for key, base, payload in rows
                ]
                db.executemany(
                    "UPDATE drafts SET reviewed = ? WHERE id = ?",
                    [(current.hex(), row[0]) for row in rows],
                )
                return {"version": current.hex(), "workbook": workbook, "drafts": drafts}

            key, version = apply
            # Keep the receipt in the same transaction that consumes the draft.
            # A retry names the reviewed version, even after the file has changed.
            db.execute("""CREATE TABLE IF NOT EXISTS applied (
                id TEXT PRIMARY KEY, binding TEXT, reviewed TEXT, result TEXT
            )""")
            receipt = db.execute(
                "SELECT reviewed,result FROM applied WHERE id = ? AND binding = ?", (key, binding)
            ).fetchone()
            if receipt is not None:
                if receipt[0] != version:
                    raise CellDraftChanged
                return dict(json.loads(receipt[1]))
            row = db.execute(
                "SELECT payload,reviewed FROM drafts WHERE id = ? AND binding = ?", (key, binding)
            ).fetchone()
            if row is None:
                raise FileNotFoundError
            if row[1] != version or _digest(path).hex() != version:
                raise CellDraftChanged
            args = json.loads(row[0])
            # An external table might have changed since the rejected proposal.
            if any("from_csv" in block for block in args["blocks"]):
                raise ValueError("Review the source table separately.")
            result = toolkit.write_xlsx_cells(str(path), **args)
            # openpyxl returns date-formatted formula results as Python values.
            # Serve exactly the JSON stored for a later retry.
            receipt_json = json.dumps(
                result, default=lambda v: v.isoformat() if isinstance(v, (date, time)) else str(v)
            )
            db.execute(
                "INSERT INTO applied VALUES (?,?,?,?)", (key, binding, version, receipt_json)
            )
            db.execute("DELETE FROM drafts WHERE id = ?", (key,))
            return dict(json.loads(receipt_json))

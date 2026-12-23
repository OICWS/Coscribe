"""An unfinished sidebar group change survives its server process, not just its exception."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

from ..state_files import StateUnreadable, read_text_with_retry, write_state
from ..thread_paths import is_thread_id


def sync_records(folder: Path, files: list[Path]) -> None:
    # A removed empty record needs only its directory entry flushed. On Windows the file
    # handle must allow writing for FlushFileBuffers; directories have no portable equivalent.
    for file in files:
        try:
            with file.open("r+b") as stream:
                os.fsync(stream.fileno())
        except FileNotFoundError:
            continue
    if os.name != "nt":
        directory = os.open(folder, os.O_RDONLY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)


@dataclass(frozen=True)
class GroupChange:
    old: str
    new: str | None
    members: list[str]

    def keep(self, path: Path) -> None:
        # No conversation text, output paths or other sidebar fields belong in this intent.
        write_state(path, [self.old, self.new, self.members], private=True)
        sync_records(path.parent, [path])

    @classmethod
    def read(cls, path: Path) -> GroupChange | None:
        try:
            value = json.loads(read_text_with_retry(path))
            if not isinstance(value, list) or len(value) != 3:
                raise ValueError
            old, new, members = value
            if (
                not isinstance(old, str)
                or not old
                or (new is not None and not isinstance(new, str))
            ):
                raise ValueError
            if not isinstance(members, list) or not all(
                isinstance(t, str) and is_thread_id(t) for t in members
            ):
                raise ValueError
            return cls(old, new, members)
        except FileNotFoundError:
            return None
        except (ValueError, OSError, RecursionError) as exc:
            # An unreadable intent is not evidence that the previous operation completed.
            raise StateUnreadable("Could not read the pending group change. Try again.") from exc

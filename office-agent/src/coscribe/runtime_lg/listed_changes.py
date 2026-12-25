"""Whether the change lists a turn's writes returned already settle a request of many parts.

A tool or script that writes an Office file returns what differs from the file before it
(tools/_what_changed.py), so the model has seen what it changed. Sending the request back beside
the files is a whole step more, and is worth it only where a list is missing or cut, or where the
request names something the files don't have and the lists don't show as taken out."""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from langchain_core.messages import ToolMessage

from .delivery_check import OFFICE_SUFFIXES, destinations
from .messages import tool_result_value
from .tool_deferral import unwrap_use_tool_call

# What these write holds only what another file holds.
_COPIES = frozenset({"CopyFile", "MoveFile"})
_A_FILE = re.compile(r"[\w./\\-]+\.[A-Za-z]{2,5}\b")
# A code (TRAIN-042) or an amount. A small whole number is more often a count of things to do.
_VALUE = re.compile(
    r"(?<![A-Za-z0-9_.])(?:(?<!-)[A-Za-z]+(?:[-_/][A-Za-z0-9]+)*[-_/]\d[A-Za-z0-9_-]*"
    r"|\d[\d,]*\.\d+|\d{1,3}(?:,\d{3})+|\d{3,})(?![A-Za-z0-9_])"
)


def exact_values(request: str) -> list[str]:
    """The codes and amounts that a request gives."""
    return list(dict.fromkeys(_VALUE.findall(_A_FILE.sub(" ", request))))


class ChangeLists:
    """The lists the writes of a turn returned, by file."""

    def __init__(
        self, turn: Sequence[Any], writers: set[str], resolve_file: Callable[[str], Path]
    ) -> None:
        self._whole: dict[Path, bool] = {}
        self._entries: list[dict[str, Any]] = []
        calls = {
            call["id"]: unwrap_use_tool_call(call["name"], call.get("args") or {})
            for message in turn
            for call in getattr(message, "tool_calls", None) or []
        }
        for message in turn:
            if not isinstance(message, ToolMessage) or message.status == "error":
                continue
            name, args = calls.get(message.tool_call_id, ("", {}))
            value = tool_result_value(message.content)
            for path, entry in _writes(
                name, args, value if isinstance(value, dict) else {}, writers
            ):
                try:
                    file = resolve_file(path)
                except Exception:
                    continue
                self._whole[file] = self._whole.get(file, True) and _is_whole(entry)
                self._entries.append(entry or {})

    def settle(self, files: Sequence[Path], absent: Sequence[str]) -> bool:
        """Whether every one of `files` came with its whole list, something changed in them, and
        what the request names and they lack was taken out."""
        return (
            all(self._whole.get(file, False) for file in files)
            and any(
                isinstance(entry.get("changes"), list)
                or entry.get("other_changes")
                or entry.get("new_sheets")
                for entry in self._entries
            )
            and all(map(self._took_out, absent))
        )

    def _took_out(self, words: str) -> bool:
        """Whether a list shows `words` in what was there before."""
        return any(
            words.casefold() in str(change.get("before", "")).casefold()
            for entry in self._entries
            if isinstance(entry.get("changes"), list)
            for change in entry["changes"]
        )


def _is_whole(entry: dict[str, Any] | None) -> bool:
    return bool(entry) and not (
        entry.get("not_compared") or entry.get("changes_not_listed")  # type: ignore[union-attr]
    )


def _writes(
    name: str, args: dict[str, Any], value: dict[str, Any], writers: set[str]
) -> list[tuple[str, dict[str, Any] | None]]:
    """Each Office file a call wrote, with its list."""
    listed = value.get("what_changed")
    entries = [e for e in listed if isinstance(e, dict)] if isinstance(listed, list) else []
    if name in writers and name not in _COPIES:
        # A copy that a refused overwrite was saved as is named in the result only.
        saved = [value["path"]] if value.get("saved_as_copy") else destinations(args)
        found = [(path, entries[0] if entries else None) for path in saved]
    else:
        by_file = {e.get("file"): e for e in entries}
        found = [(path, by_file.get(path)) for path in value.get("files_written") or []]
    return [
        (path, entry)
        for path, entry in found
        if isinstance(path, str) and path.lower().endswith(OFFICE_SUFFIXES)
    ]

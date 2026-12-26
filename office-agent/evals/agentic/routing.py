"""Measure a single turn against its named output, independently of how it was made."""

from __future__ import annotations

import json
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class Route:
    source: str
    output: str
    native_tool: str | None
    check: Callable[[bytes, bytes], bool]


class Observation:
    def __init__(self, route: Route, workspace: Path):
        self.route = route
        self.source = workspace / route.source
        self.output = workspace / route.output
        self.original = self.source.read_bytes()
        self.first_valid: float | None = None

    def valid(self) -> bool:
        # Part-written files, corrupt packages and unchanged save-as copies all fail.
        try:
            if (
                not self.output.is_file()
                or self.output.is_symlink()
                or self.source.read_bytes() != self.original
            ):
                return False
            candidate = self.output.read_bytes()
            return candidate != self.original and self.route.check(self.original, candidate)
        except Exception:  # noqa: BLE001 -- an unreadable model output is a failed task
            return False

    def observe(self) -> None:
        if self.first_valid is None:
            sampled = time.time()
            if self.valid():
                self.first_valid = sampled

    def metrics(self, calls: Counter[str]) -> dict[str, Any]:
        # Path writes include unmodified copies. Only the file oracle can qualify a sample.
        record = self.source.parent.parent / "state" / "turns.jsonl"
        turn = {}
        if record.is_file():
            for line in record.read_text(encoding="utf-8").splitlines():
                entry = json.loads(line)
                if entry["kind"] == "conversation" and not entry.get("notice"):
                    turn = entry
                    break
        elapsed = None
        if self.first_valid is not None and turn:
            elapsed = round(
                self.first_valid - datetime.fromisoformat(turn["started"]).timestamp(), 2
            )
        counts: Counter[str] = Counter()
        for name, n in calls.items():
            counts[name.removeprefix("UseTool:")] += n
        # A write held for approval has no tool_started event. The turn record
        # counts the actual calls, including the tools behind UseTool.
        if turn:
            counts = Counter({name: row["calls"] for name, row in turn["tools"].items()})
        native = self.route.native_tool
        return {
            "tool_calls": dict(counts),
            "tool_call_count": sum(counts.values()),
            "native_tool": native,
            "native_tool_used": bool(native and counts[native]),
            "script_calls": counts["RunPython"] + counts["RunNode"],
            "tool_search_calls": counts["ToolSearch"],
            "first_valid_file_seconds": elapsed,
            "final_reply_seconds": turn.get("final_reply"),
        }

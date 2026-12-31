"""How each turn went, kept on this machine: one JSON line per turn with its model calls,
tokens, tools and outcome (decision 0045). A conversation's turn, a sub-agent's run and a
workflow agent step's run each leave one, told apart by `kind`. It holds none of the words: no
message text, no tool arguments and no tool results, only the start of a tool's error text."""

from __future__ import annotations

import contextlib
import json
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ..runtime_lg import chat_turn, redact_secrets
from ..tools import WorkspaceScope
from .activity import _is_scratch

_AFTER = {
    "CheckDocument": "checks",
    "PreviewSlides": "renders",
    "ConvertFile": "renders",
    "ViewImage": "image_views",
    "RunPython": "commands",
    "RunNode": "commands",
    "run_code_command": "commands",
}

observed = chat_turn.observed

# An error's first lines name what went wrong; the rest is usually the content it choked on.
_ERROR_CHARS = 300
# A turn that fails the same way fifty times says nothing more the fiftieth time.
_ERRORS_KEPT = 20
# About ten thousand turns. The file before it is kept, so a reader always has a recent run
# of turns, and nothing grows without a limit on a disk nobody looks at.
_MAX_BYTES = 5_000_000


def turns_path(state_dir: str | Path) -> Path:
    """One file for every conversation, as the audit log is: a turn's line is joined to its
    approval decisions by conversation id and time."""
    return Path(state_dir) / "turns.jsonl"


class TurnRecorder:
    """Counts one turn as it runs and writes its line when it ends."""

    def __init__(self, state_dir: str | Path, **head: Any) -> None:
        self._path = turns_path(state_dir)
        self._head = {"started": datetime.now(UTC).isoformat(), **head}
        self._clock = time.monotonic()
        self._model_calls = 0
        self._pending = 0
        self._request_tokens: dict[str, int] | None = None
        self._tokens: dict[str, int | None] = {
            "input_tokens": 0,
            "cached_tokens": 0,
            "output_tokens": 0,
        }
        self._tools: dict[str, dict[str, int]] = {}
        self._tool_errors: list[dict[str, str]] = []
        self._error: BaseException | None = None
        self._reply: float | None = None
        self._counts = dict.fromkeys(_AFTER.values(), 0)
        self._writes: dict[Path, tuple[float, float, dict[str, int]]] = {}
        self._sent: dict[Path, None] = {}

    def _elapsed(self) -> float:
        return round(time.monotonic() - self._clock, 2)

    def reply(self) -> None:
        self._reply = self._elapsed()

    def wrote(self, path: Path) -> None:
        now = self._elapsed()
        first = self._writes[path][0] if path in self._writes else now
        self._writes[path] = first, now, self._counts.copy()

    def moved(self, source: Path, destination: Path) -> None:
        # A rename changes neither the bytes nor the first-write order.
        self._writes = {
            destination if path == source else path: timing
            for path, timing in self._writes.items()
            if path != destination
        }

    def result(
        self,
        name: str,
        value: Any,
        error: bool,
        scope: WorkspaceScope,
        args: dict[str, Any] | None = None,
    ) -> None:
        # A conversion hit neither ran a renderer nor wrote a new revision.
        if (
            name in {"CheckDocument", "PreviewSlides", "ConvertFile"}
            and not error
            and isinstance(value, dict)
            and "reuse_note" in value
        ):
            return
        if group := _AFTER.get(name):
            self._counts[group] += 1
        if error or not isinstance(value, dict):
            return
        if name == "SendUserFile":
            paths = value.get("sent")
        elif name == "ConvertFile":
            # The result drops the allowed-folder root. The default output is beside the input.
            output = (args or {}).get("output_path")
            source = (args or {}).get("path")
            shown = value.get("path")
            if not output and isinstance(source, str) and isinstance(shown, str):
                with contextlib.suppress(OSError, ValueError, RuntimeError):
                    output = str(scope.resolve(source).with_suffix(Path(shown).suffix))
            paths = [output or shown]
        elif name in {"RunPython", "RunNode", "SaveConnectorFile"}:
            # Snapshot after counting the command so it never counts against its own output.
            paths = value.get("files_written")
        else:
            return
        if not isinstance(paths, list):
            return
        for item in paths:
            path = item.get("path") if isinstance(item, dict) else item
            if isinstance(path, str):
                with contextlib.suppress(OSError, ValueError, RuntimeError):
                    target = scope.resolve(path)
                    if name == "SendUserFile":
                        self._sent[target] = None
                    elif name in {"RunPython", "RunNode"} and target in self._writes:
                        first, last, _ = self._writes[target]
                        self._writes[target] = first, last, self._counts.copy()
                    else:
                        self.wrote(target)

    def _files(self, scope: WorkspaceScope) -> list[dict[str, Any]]:
        files: list[dict[str, Any]] = []
        for path in self._sent or self._writes:
            if not self._sent and (_is_scratch(scope.relative(path)) or not path.is_file()):
                continue
            if path not in self._writes:
                files.append(dict(first_write=None, last_change=None, after=None))
                continue
            first, last, before = self._writes[path]
            after = {key: count - before[key] for key, count in self._counts.items()}
            files.append(dict(first_write=first, last_change=last, after=after))
        return files

    def _count_request(self) -> None:
        self._model_calls += 1
        # The producer can start another request before we drain the preceding update.
        self._pending = max(0, self._pending - 1)
        for key, total in self._tokens.items():
            amount = (self._request_tokens or {}).get(key)
            self._tokens[key] = None if total is None or amount is None else total + amount
        self._request_tokens = None

    def model_call(self, usage: Any = None) -> None:
        if not self._request_tokens:
            self.usage(usage)
        self._count_request()
        # A call that answered after one that failed is a retry that worked.
        self._error = None

    def discard_model_call(self) -> None:
        """Settle only the interrupted invocation; the next attempt may already be starting."""
        if self._pending or self._request_tokens is not None:
            self._count_request()

    def usage(self, usage: Any) -> None:
        """A provider may send usage in several chunks, or only on the last one."""
        if self._request_tokens is None:
            self._request_tokens = {}
        if not usage:
            return
        for key, amount in (
            ("input_tokens", usage.get("input_tokens")),
            ("cached_tokens", (usage.get("input_token_details") or {}).get("cache_read")),
            ("output_tokens", usage.get("output_tokens")),
        ):
            if amount is not None:
                self._request_tokens[key] = self._request_tokens.get(key, 0) + int(amount)

    def tool(self, name: str, *, is_error: bool, result: Any = None) -> None:
        count = self._tools.setdefault(name, {"calls": 0, "errors": 0})
        count["calls"] += 1
        if not is_error:
            return
        count["errors"] += 1
        if len(self._tool_errors) < _ERRORS_KEPT:
            text = result if isinstance(result, str) else json.dumps(result, default=str)
            self._tool_errors.append(
                {"tool": name, "text": str(redact_secrets(text[:_ERROR_CHARS]))}
            )

    def count(self, mode: str, chunk: Any) -> None:
        if mode == chat_turn.MODEL_START:
            self._pending += 1
        else:
            chat_turn.count_event(self, mode, chunk)

    def failed(self, error: BaseException) -> None:
        # A retry shares this recorder but must not inherit a partial response's usage.
        while self._pending or self._request_tokens is not None:
            self._count_request()
        self._error = error

    def finish(self, *, stopped: bool, scope: WorkspaceScope | None = None) -> None:
        """Write the turn's line. Writing never fails the turn: a full disk or a locked file
        loses the line, not the reply."""
        if self._pending or self._request_tokens is not None:
            self.failed(EOFError())
        if not self._model_calls and not self._tools and self._error is None:
            # A command such as /plan, or a stop before anything ran: nothing to learn from.
            return
        error = None if stopped else self._error
        line = {
            **self._head,
            "seconds": self._elapsed(),
            "outcome": "error" if error else "stopped" if stopped else "completed",
            # The exception's type only: its text can quote the conversation.
            "error": type(error).__name__ if error else None,
            "model_calls": self._model_calls,
            **(self._tokens if self._model_calls else dict.fromkeys(self._tokens)),
            "tools": self._tools,
            "tool_errors": self._tool_errors,
        }
        with contextlib.suppress(OSError):
            if scope is not None:
                line["file_timing"] = "last_observed_path_write_to_final_reply"
                line["final_reply"] = self._reply
                line["delivered" if self._sent else "candidates"] = self._files(scope)
            self._path.parent.mkdir(parents=True, exist_ok=True)
            if self._path.is_file() and self._path.stat().st_size > _MAX_BYTES:
                self._path.replace(self._path.with_suffix(".1.jsonl"))
            with self._path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(line, ensure_ascii=False) + "\n")


def run_recorder(state_dir: str | Path, thread_id: str) -> Callable[[dict[str, Any]], TurnRecorder]:
    """What a sub-agent's run or a workflow agent step's pass is given to keep its line: the
    runtime says what the run is, the conversation which conversation it belongs to."""
    return lambda head: TurnRecorder(state_dir, thread_id=thread_id, **head)

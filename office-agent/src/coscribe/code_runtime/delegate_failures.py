"""Per-delegate failure accounting. These labels never grant permission to run a tool."""

from __future__ import annotations

import json
from collections import deque
from pathlib import PureWindowsPath
from typing import Any

# Values of these PowerShell options are not the target of the command.
_VALUE_OPTIONS = {
    "-encoding",
    "-totalcount",
    "-first",
    "-head",
    "-tail",
    "-last",
    "-readcount",
    "-erroraction",
    "-ea",
    "-delimiter",
    "-filter",
    "-pattern",
    "-pathtype",
}
_OPERATIONS = {
    "get-content": "read",
    "gc": "read",
    "cat": "read",
    "type": "read",
    "import-csv": "read",
    "test-path": "exists",
    "remove-item": "delete",
}


def _operation(name: str, args: dict[str, Any]) -> tuple[tuple[str, ...], str]:
    from .thread import _POWERSHELL_SYNTAX, _words, shell_script

    if name in ("CopyFile", "MoveFile"):
        source, destination = str(args.get("source")), str(args.get("destination"))
        return (name, source, destination), f"{name} {source} -> {destination}"
    for key in ("path", "file_path", "target", "file", "source", "url"):
        if target := args.get(key):
            return (name, str(target)), f"{name} {target}"
    script = args.get("script") or args.get("command")
    if isinstance(script, str):
        # A later pipeline stage or statement can fail on a different target.
        command = shell_script(script) or script
        words = _words(command) if _POWERSHELL_SYNTAX.isdisjoint(command) else None
        if words and (verb := words[0].lower()) in _OPERATIONS:
            rest = iter(words[1:])
            for word in rest:
                if word.lower() in _VALUE_OPTIONS:
                    next(rest, None)
                elif not word.startswith("-"):
                    target = str(PureWindowsPath(word)).casefold()
                    return (_OPERATIONS[verb], target), f"{words[0]} {word}"
        # Never conflate unrelated programs just because both ran through the same shell.
        return (name, script), name
    return (name, json.dumps(args, sort_keys=True, default=str)), name


def _kind(error: str, denied: bool) -> str:
    text = error.lower()
    if denied or any(s in text for s in ("access denied", "permission denied", "not permitted")):
        return "denied"
    if any(s in text for s in ("timeout", "timed out", "temporarily", "try again", "busy", "429")):
        return "transient"
    return "tooling"


class DelegateFailures:
    """A success clears only that operation's streak. Keep the first error and recent progress."""

    def __init__(self) -> None:
        self._failed: dict[tuple[str, ...], tuple[int, str]] = {}
        self._denial = ""
        self._progress: deque[str] = deque(maxlen=3)
        self.reason: str | None = None

    def observe(
        self,
        name: str,
        args: dict[str, Any],
        error: str | None,
        *,
        denied: bool = False,
        output: str = "",
    ) -> None:
        if self.reason:
            return
        key, label = _operation(name, args)
        label = label[:120]
        if error is None and not denied:
            self._failed.pop(key, None)
            self._progress.append(f"{label} succeeded: {output[:160]}")
            return

        message = error or "Permission denied"
        kind = _kind(message, denied)
        if kind == "denied":
            self._denial = f"{label} denied"
        count, first = self._failed.get(key, (0, f"{label} ({kind}): {message[:500]}"))
        self._failed[key] = count + 1, first
        if count + 1 == 3:
            self.reason = f"Stopped after 3 failures. First failure: {first}"
            if self._progress:
                self.reason += "\nPartial work: " + self._summary()

    def _summary(self) -> str:
        return "\n".join(filter(None, (self._denial, *self._progress)))

    def outcomes(self) -> str:
        """Keep mixed outcomes visible even if the delegate summarises them as one denial."""
        return self._summary() if self._denial and self._progress else ""

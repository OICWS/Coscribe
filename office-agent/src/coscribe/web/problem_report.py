"""One file about a problem with the app itself, which the person reads and then saves
(decision 0102). It holds versions, the outcome of each `/doctor` check and where the code failed.
A log line, an error's message or a path can quote a key, a chat or a file name, so none of their
text is copied: each value is a number or a name that this program itself defines."""

from __future__ import annotations

import builtins
import contextlib
import importlib.util
import json
import platform
import re
import sys
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .. import __version__
from ..runtime_lg import redact_secrets

FORMAT = "coscribe-problem-report/1"
# What goes in from a check is named here. Its name, detail and fix are sentences for the person's
# own screen and can hold a path or what a provider answered.
_CHECK_IDS = frozenset({"model", "python", "node", "conversion", "browser", "isolation", "sandbox"})
_REASONS = frozenset(
    {"none", "timeout", "does_not_start", "panel_only", "unsupported", "untested", "not_set_up"}
)
_WORDS_CHARS = 2000
_STACK_CHARS = 20_000
_LOG_BYTES = 2_000_000
_LINE_CHARS = 1000
_PROBLEMS_KEPT = 20
_PLACES_KEPT = 12

_HEADER = re.compile(r"(DEBUG|INFO|WARNING|ERROR|CRITICAL):(?:([^:\s]+):|\s)")
_FRAME = re.compile(r'.*[\\/"](coscribe\w*(?:[\\/]\w+)*)\.py", line (\d{1,6})\b')
_RAISED = re.compile(r"([A-Za-z_][\w.]*)(?::|$)")
# Python draws the members of an exception group behind a margin, each under a numbered rule.
_GROUP_MARGIN = re.compile(r"\s*[|+] ?")
_GROUP_MEMBER = re.compile(r"\s*\+[-+]+ \d+ -+$")
_BUNDLE_PLACE = re.compile(r"([\w.-]+\.js):(\d{1,7}):(\d{1,7})")
_REACT_ERROR = re.compile(r"Minified React error #(\d{1,3});")
_WINDOW_ERRORS = frozenset(
    {
        "Error",
        "AggregateError",
        "DOMException",
        "EvalError",
        "RangeError",
        "ReferenceError",
        "SyntaxError",
        "TypeError",
        "URIError",
    }
)


def error_name(name: str) -> str:
    """`name` when it is an exception class this program has loaded, otherwise "other": text that
    only looks like a class name can come from anywhere."""
    module, _, attribute = name.rpartition(".")
    owner = sys.modules.get(module) if module else builtins
    # Not getattr: a module may import, or raise, for a name it is only asked about.
    found = getattr(owner, "__dict__", {}).get(attribute)
    return name if isinstance(found, type) and issubclass(found, BaseException) else "other"


def error_type(error: BaseException) -> str:
    kind = type(error)
    builtin = kind.__module__ == "builtins"
    return error_name(kind.__qualname__ if builtin else f"{kind.__module__}.{kind.__qualname__}")


def _report_checks(
    checks: Sequence[Mapping[str, Any]], local_names: frozenset[str]
) -> list[dict[str, Any]]:
    # When the check itself raises, /doctor uses its registered function name as the id.
    known = _CHECK_IDS | local_names
    rows = []
    for check in checks:
        key, state = check.get("id"), check.get("state")
        if not isinstance(key, str) or key not in known or state not in ("ok", "off", "problem"):
            continue
        row: dict[str, Any] = {"id": key, "state": state}
        reason, status = check.get("reason"), check.get("status")
        if isinstance(reason, str) and reason and (
            reason in _REASONS or error_name(reason) != "other"
        ):
            row["reason"] = reason
        if key == "model" and type(status) is int and 100 <= status < 600:
            row["status"] = status
        rows.append(row)
    return rows


def _logger_name(name: str | None) -> str:
    if name is None:
        return "uvicorn"
    return name if name in sys.modules else "other"


def _is_ours(module: str) -> bool:
    """Whether Coscribe ships this module, loaded in this run or not."""
    with contextlib.suppress(ImportError, ValueError):
        return module in sys.modules or importlib.util.find_spec(module) is not None
    return False


def problems_in(log: str) -> list[dict[str, Any]]:
    """The errors a server log shows, oldest first: which part logged each, the exception types
    and the lines of Coscribe's own code, without a word of the messages."""
    seen: dict[str, dict[str, Any]] = {}
    entry: dict[str, Any] = {}
    raising = False

    def close() -> None:
        if not entry or not (entry["level"] in ("ERROR", "CRITICAL") or entry["errors"]):
            return
        entry["at"] = entry["at"][-_PLACES_KEPT:]
        key = json.dumps(entry)
        # Moved to the end: the same error again is a recent one.
        times = seen.pop(key, {"times": 0})["times"]
        seen[key] = {**entry, "times": times + 1}

    for whole in log.splitlines():
        raw = whole[:_LINE_CHARS]
        if header := _HEADER.match(raw):
            close()
            level, name = header.groups()
            entry = {"level": level, "logger": _logger_name(name), "errors": [], "at": []}
            raising = False
            continue
        if entry and _GROUP_MEMBER.match(raw):
            raising = True
            continue
        line = _GROUP_MARGIN.sub("", raw, count=1) if raw[:1] in " |+" else raw
        if "Traceback (most recent call last):" in line:
            entry = entry or {"level": "ERROR", "logger": "other", "errors": [], "at": []}
            raising = True
        elif raising and (frame := _FRAME.match(line)):
            module = re.sub(r"[\\/]", ".", frame[1])
            if _is_ours(module):
                entry["at"].append(f"{module}:{frame[2]}")
        elif raising and (raised := _RAISED.match(line)):
            entry["errors"].append(error_name(raised[1]))
            raising = False
    close()
    return list(seen.values())[-_PROBLEMS_KEPT:]


def server_errors(state_dir: Path) -> list[dict[str, Any]]:
    """This run's log and the one before it, which the desktop app keeps beside the state folder.
    There is none when Coscribe was started by hand."""
    runs: list[dict[str, Any]] = []
    for run, name in (("current", "coscribe-server.log"), ("previous", "coscribe-server.log.old")):
        path = state_dir.resolve().parent / "logs" / name
        try:
            with path.open("rb") as stream:
                size = stream.seek(0, 2)
                stream.seek(max(0, size - _LOG_BYTES))
                log = stream.read().decode("utf-8", errors="replace")
            written = path.stat().st_mtime
        except OSError:
            continue
        last = datetime.fromtimestamp(written, UTC).isoformat(timespec="seconds")
        runs.append({"run": run, "last_written": last, "problems": problems_in(log)})
    return runs


def window_error(name: str, stack: str, scripts: Path) -> dict[str, Any]:
    """Where the window's own code failed. A place counts only in a file this build ships."""
    stack = stack[:_STACK_CHARS]
    react = _REACT_ERROR.search(stack)
    places = [
        f"{file}:{line}:{column}"
        for file, line, column in _BUNDLE_PLACE.findall(stack)
        if (scripts / file).is_file()
    ]
    return {
        "error": name if name in _WINDOW_ERRORS else "other",
        "react_error": int(react[1]) if react else None,
        "at": places[:_PLACES_KEPT],
    }


def problem_report(
    *,
    state_dir: Path,
    checked: datetime,
    checks: Sequence[Mapping[str, Any]],
    crash: dict[str, Any] | None,
    words: str,
    local_names: frozenset[str] = frozenset(),
) -> bytes:
    """The whole file. The window shows these bytes and saves these bytes."""
    report = {
        "format": FORMAT,
        "created": datetime.now(UTC).isoformat(timespec="seconds"),
        "coscribe": __version__,
        "system": {
            "name": platform.system(),
            "release": platform.release(),
            "version": platform.version(),
            "machine": platform.machine(),
        },
        "checked": checked.isoformat(timespec="seconds"),
        "checks": _report_checks(checks, local_names),
        "window_error": crash,
        "server_errors": server_errors(state_dir),
        "words": str(redact_secrets(words.strip()))[:_WORDS_CHARS],
    }
    return (json.dumps(report, ensure_ascii=False, indent=2) + "\n").encode(errors="replace")

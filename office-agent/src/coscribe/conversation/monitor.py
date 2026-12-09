"""Monitor: a running background script or command reports the lines it prints as they come,
each batch a turn of the conversation, where otherwise only its end is reported. It reads the
task's log, so it works the same for a process coscribe supervises and one in the AppContainer.
In memory, like the task's own supervision: a restart ends the watch."""

from __future__ import annotations

import asyncio
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

from ..runtime import tool_metadata
from ..tools import BackgroundTaskStore
from ..tools.exec import without_guard_warnings

MONITOR_PREFIX = "[Background task output]"
_POLL_SECONDS = 1.0
# A watch that has said this much is narrating the log; the task's end still comes.
_MOST_UPDATES = 20
_MOST_LINES = 40
_LONGEST_LINE = 400

# (key, text) -> False while a message under that key is still waiting to be delivered.
Tell = Callable[[str, str], bool]

_WATCHES: dict[str, asyncio.Task[None]] = {}


def _update(description: str, task_id: str, lines: list[str], dropped: int, last: bool) -> str:
    text = f'{MONITOR_PREFIX} "{description}" (task {task_id}) printed:\n\n' + "\n".join(lines)
    if dropped:
        text += f"\n\n({dropped} earlier matching lines not shown.)"
    if last:
        text += (
            f"\n\nThis watch has sent its {_MOST_UPDATES} updates and stopped; the task's end "
            "still comes as its own message."
        )
    return text


async def _watch(
    store: BackgroundTaskStore,
    task_id: str,
    pattern: re.Pattern[str] | None,
    tell: Tell,
    poll: float,
    offset: int,
) -> None:
    log = store.log_path(task_id)
    partial = ""
    waiting: list[str] = []
    dropped = updates = 0
    while updates < _MOST_UPDATES:
        await asyncio.sleep(poll)
        task = store.load(task_id)
        # Its end report carries the last of its output.
        if task is None or task.status != "running":
            return
        if log.is_file() and log.stat().st_size > offset:
            with log.open("rb") as handle:
                handle.seek(offset)
                chunk = handle.read()
            offset += len(chunk)
            *complete, partial = (partial + chunk.decode("utf-8", errors="replace")).split("\n")
            for line in without_guard_warnings("\n".join(complete)).splitlines():
                line = line.rstrip()
                if line and (pattern is None or pattern.search(line)):
                    waiting.append(line[:_LONGEST_LINE])
            if len(waiting) > _MOST_LINES:
                dropped += len(waiting) - _MOST_LINES
                waiting = waiting[-_MOST_LINES:]
        if not waiting:
            continue
        last = updates + 1 == _MOST_UPDATES
        if tell(f"monitor:{task_id}", _update(task.description, task_id, waiting, dropped, last)):
            updates += 1
            waiting, dropped = [], 0


def build_monitor_tools(
    state_dir: str | Path, thread_id: str, tell: Tell, poll: float = _POLL_SECONDS
) -> list[Callable[..., Any]]:
    store = BackgroundTaskStore(state_dir)

    async def monitor(task_id: str, pattern: str = "") -> dict[str, Any]:
        """Watch a running background script or command (RunScriptInBackground,
        RunCommandInBackground): each line it prints from now on that matches `pattern` comes to
        you as a message of its own, a few at a time, so you can act while it runs: a progress
        line, an error, a file it says it wrote. Without it you hear only how the task ended.
        Use a pattern that picks out the lines you'd act on; every line of a chatty task is
        noise. Stops after 20 updates, or when the task ends; calling it again replaces the
        watch.

        Args:
            task_id: the running task, as RunScriptInBackground or ListBackgroundTasks gave it
            pattern: a regular expression a line must contain to be sent ("ERROR|Saved"); empty
                sends every line
        """
        task = store.load(task_id)
        if task is None or task.thread_id != thread_id:
            raise ValueError(f"No background task {task_id!r} in this conversation.")
        if task.status != "running":
            raise ValueError(f"Task {task_id} has already ended ({task.status}).")
        try:
            compiled = re.compile(pattern) if pattern else None
        except re.error as error:
            raise ValueError(f"Not a regular expression: {error}") from error
        previous = _WATCHES.pop(task_id, None)
        if previous is not None:
            previous.cancel()
        log = store.log_path(task_id)
        start = log.stat().st_size if log.is_file() else 0
        watch = asyncio.get_running_loop().create_task(
            _watch(store, task_id, compiled, tell, poll, start)
        )
        _WATCHES[task_id] = watch

        def forget(done: asyncio.Task[None]) -> None:
            if _WATCHES.get(task_id) is done:
                del _WATCHES[task_id]

        watch.add_done_callback(forget)
        return {
            "watching": task_id,
            "pattern": pattern,
            "note": "Lines come as messages of their own; end your turn or go on with other work.",
        }

    return [
        tool_metadata(monitor, name="Monitor", risk_category="READ", category="background_tasks")
    ]

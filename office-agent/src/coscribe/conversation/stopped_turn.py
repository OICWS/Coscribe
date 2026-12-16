"""What a turn the user stopped leaves behind. The reply it had written so far stays in the
history and on the page instead of being replaced by a bare marker, and the next turn starts
knowing it was stopped, which calls were cut off and what still runs in the background (a stop
leaves background work going)."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Protocol

from ..runtime_lg import chat_turn
from ..tools import BackgroundTaskStore, SubAgentTaskStore


class StoppedTurnHost(Protocol):
    thread_id: str
    settings: Any
    lg_agent: Any
    config: dict[str, Any]
    _stop_requested: bool


def still_running(state_dir: str | Path, thread_id: str) -> list[str]:
    """The background scripts, commands and sub-agents of the conversation that still run."""
    scripts = BackgroundTaskStore(state_dir).list_for_thread(thread_id)
    agents = SubAgentTaskStore(state_dir).list_for_thread(thread_id)
    return [f'"{t.description}"' for t in scripts if t.status == "running"] + [
        f'sub-agent "{t.description}"' for t in agents if t.background and t.status == "running"
    ]


async def keep_stopped_turn(host: StoppedTurnHost, text: str, *, keep: bool = True) -> str:
    """Writes what the stopped turn said and the note for the next one into the history, and
    returns what the page shows for the turn. A turn cancelled without a stop (the socket
    dropped) keeps nothing, since a reconnect resumes it."""
    if not host._stop_requested:
        return "[stopped]"
    running = still_running(host.settings.state_dir, host.thread_id)
    shown = f"{text.strip()}\n\n[stopped]" if text.strip() else "[stopped]"
    if running:
        shown += (
            f"\n\n({len(running)} background task(s) still running; "
            "stop them in the Background tasks panel.)"
        )
    # A conversation being deleted must not be written back.
    if not keep:
        return shown
    await chat_turn.save_stopped_chat(host.lg_agent, host.config, text, running)
    return shown

"""Read a scheduled run without continuing it or emitting step events (0077)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ..tools import ScheduledRun


@dataclass(frozen=True)
class RunState:
    """The application status and the one question currently presented to the caller."""

    status: str
    waiting: dict[str, Any] | None = None

    @classmethod
    def review(cls, run: ScheduledRun | None, *, granted: bool) -> RunState | None:
        """Review uses the current owner. Never recover a missing question from a checkpoint."""
        if run is None or not granted or (run.pdf_insert and run.pdf_insert.get("revoked")):
            return None
        return cls.recorded(run)

    @classmethod
    def recorded(cls, run: ScheduledRun) -> RunState:
        """Read the owner's public snapshot. A checkpoint may lag an accepted answer."""
        if run.status not in ("needs_approval", "waiting"):
            return cls(run.status)
        # The owner redacts revoked steps and keeps approval IDs on the public run.
        steps = run.to_dict()["steps"]
        waiting = next((s for s in reversed(steps) if s.get("status") == "waiting"), None)
        return cls(run.status, waiting)

    @classmethod
    def from_checkpoint(cls, snapshot: Any) -> RunState:
        """After a successful turn, project the first interrupt in the executor's order."""
        for task in snapshot.tasks:
            for interrupt in task.interrupts:
                return cls.interrupted(interrupt.value)
        return cls("completed")

    @classmethod
    def interrupted(cls, value: Any) -> RunState:
        """Only a workflow wait step wakes automatically (0033)."""
        request = value if isinstance(value, dict) else {}
        pause = request.get("pause")
        timed = isinstance(pause, dict) and pause.get("kind") == "wait"
        return cls("waiting" if timed else "needs_approval", request)

    @classmethod
    async def after_turn(cls, graph: Any, config: dict[str, Any]) -> RunState:
        """A prompt run has no wait steps. Every interrupt needs a person."""
        snapshot = await graph.aget_state(config)
        return cls("needs_approval" if any(t.interrupts for t in snapshot.tasks) else "completed")

    @property
    def permission(self) -> dict[str, Any] | None:
        if self.waiting is None:
            return None
        asked = self.waiting.get("permission")
        if not isinstance(asked, dict):
            return None
        return {**asked, "step_id": self.waiting["step_id"]}

    @property
    def pause(self) -> dict[str, Any] | None:
        pause = self.waiting.get("pause") if self.waiting else None
        return pause if isinstance(pause, dict) else None

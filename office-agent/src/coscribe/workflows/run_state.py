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
    pdf_approval: dict[str, Any] | None = None

    @classmethod
    def recorded(cls, run: ScheduledRun) -> RunState:
        """Read the owner's public snapshot. A checkpoint may lag an accepted answer."""
        public = run.to_dict()
        status = public["status"]
        waiting = None
        if status in ("needs_approval", "waiting"):
            waiting = next(
                (s for s in reversed(public["steps"]) if s.get("status") == "waiting"), None
            )
        # Only the run owner can supply a pause ID. Older approvals have none.
        return cls(status, waiting, public.get("pdf_approval"))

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

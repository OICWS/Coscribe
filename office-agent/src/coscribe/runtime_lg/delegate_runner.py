"""One live attempt per delegated task. Only the host decides calls and saves outcomes."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from ..tools import SubAgentTask, SubAgentTaskStore, take_stop_requester
from ..workflows import AgentReply

if TYPE_CHECKING:
    from .subagents import SubAgentHost


@dataclass(frozen=True)
class DelegatePlan:
    key: str
    task: str
    instructions: str
    max_steps: int | None = None
    stall_seconds: float | None = None
    context_window: int | None = None
    version: int = 1


@dataclass
class DelegateUsage:
    tokens: int = 0
    tool_uses: int = 0
    last_tool: dict[str, Any] | None = None
    # Calls that have no result yet, by id: parallel ones finish in any order.
    _unfinished: dict[str, dict[str, Any]] = field(default_factory=dict)

    def started(self, call_id: str, name: str, args: dict[str, Any]) -> None:
        self.tool_uses += 1
        self.last_tool = {"tool_name": name, "arguments": args}
        self._unfinished[call_id] = self.last_tool

    def finished(self, call_id: str) -> dict[str, Any] | None:
        """The call this id started, or None if it isn't one still running."""
        return self._unfinished.pop(call_id, None)

    @property
    def current_tool(self) -> dict[str, Any] | None:
        return next(reversed(self._unfinished.values()), None)


@dataclass
class DelegateRun:
    host: SubAgentHost
    store: SubAgentTaskStore
    record: SubAgentTask

    def check(self, key: str) -> None:
        if key != self.record.task_id:
            raise ValueError("Wrong delegate attempt")

    async def save(self) -> None:
        self.store.save(self.record)
        await self.host.changed(self.record)

    async def progress(self, key: str, usage: DelegateUsage) -> None:
        self.check(key)
        self.record.tokens = usage.tokens
        self.record.tool_uses = usage.tool_uses
        self.record.last_tool = usage.last_tool
        self.record.current_tool = usage.current_tool
        await self.save()

    async def decide(self, pause: AgentReply) -> Any:
        self.check(pause.attempt)
        call = pause.call
        if (
            pause.status != "waiting"
            or not call
            or not call.tool
            or not isinstance(call.args, dict)
        ):
            raise ValueError("Expected a delegated call")
        decision = await self.host.decide({"name": call.tool, "args": call.args}, self.record)
        if self.record.pending_approval is not None or self.record.status != "running":
            self.record.pending_approval = None
            self.record.status = "running"
            await self.save()
        return decision

    async def drive(
        self,
        plan: DelegatePlan,
        execute: Callable[[DelegatePlan], Awaitable[AgentReply]],
        context_window: Callable[[], int | None] | None = None,
    ) -> None:
        task = self.record
        try:
            self.check(plan.key)
            if plan.version != 1:
                raise ValueError("Unsupported delegate plan")
            if context_window is not None:
                plan = replace(plan, context_window=await asyncio.to_thread(context_window))
            reply = await execute(plan)
            self.check(reply.attempt)
            if reply.status == "done" and reply.output and isinstance(reply.output.text, str):
                task.status = "succeeded"
                task.result = reply.output.text
            elif reply.status == "failed" and reply.error:
                task.status = "failed"
                task.error = reply.error
            else:
                raise ValueError("Expected a final delegate report")
            task.tokens, task.tool_uses = reply.tokens, reply.tool_calls
        except asyncio.CancelledError:
            task.status = "stopped"
            task.stopped_by = take_stop_requester(task.task_id)
            raise
        except Exception as exc:  # a failed child is reported to the parent
            logging.getLogger(__name__).warning("delegate %s failed", task.task_id, exc_info=True)
            task.status = "failed"
            task.error = (str(exc) or type(exc).__name__)[:2000]
        finally:
            task.pending_approval = None
            task.current_tool = None
            task.finished_at = datetime.now(UTC).isoformat()
            await self.save()

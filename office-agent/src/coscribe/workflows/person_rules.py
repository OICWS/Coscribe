"""The person's own blocking rules on a call a run is about to make (decision 0103): their
PreToolUse hooks, the script policy's `forbidden` rules and the workspace's deny and ask rules.
The rules live above this package, so they come in through `StepContext.rules`, and every call a
step makes is put to them: a fixed tool or script step's here, an agent step's in
`AgentRequest.authorize`."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from functools import partial
from typing import TYPE_CHECKING, Any, Literal, Protocol

from . import graph_runner as runner

if TYPE_CHECKING:
    from ..workflow_spec import Step
    from .step_work import StepContext, StepRecord

RuleSource = Literal["hook_veto", "exec_policy", "workspace_settings"]
# Why an agent step's call waits, for the audit log, when a rule of the workspace asks.
ASKED_BY_RULE = "workspace_rule"


@dataclass(frozen=True)
class Ruling:
    """A rule that stops a call, or sends it to the person."""

    action: Literal["deny", "ask"]
    source: RuleSource
    message: str


class PersonRules(Protocol):
    async def check(self, tool: str, args: dict[str, Any]) -> Ruling | None:
        """The rule that holds this call back, or None when none does."""
        ...

    def record(self, tool: str, args: dict[str, Any], ruling: Ruling, answer: bool | None) -> None:
        """Audit a fixed step's call that a rule stopped, or the person's answer to one."""
        ...


# Puts a call a rule asks about to the person: returns when they say yes, raises when not.
AskPerson = Callable[[str, dict[str, Any], Ruling], Awaitable[None]]


class _Builder(Protocol):
    ctx: StepContext
    unattended: bool

    async def emit(self, record: StepRecord) -> None: ...


async def obey(
    rules: PersonRules | None, ask: AskPerson | None, tool: str, args: dict[str, Any]
) -> None:
    """Raise StepFailed unless the person's rules let this call run."""
    from .step_work import StepFailed

    ruling = await rules.check(tool, args) if rules is not None else None
    if rules is None or ruling is None:
        return
    if ruling.action == "deny":
        rules.record(tool, args, ruling, None)
        raise StepFailed(ruling.message, blocked=True)
    if ask is None:
        rules.record(tool, args, ruling, None)
        raise StepFailed(f"{ruling.message} {CANT_ASK}", blocked=True)
    await ask(tool, args, ruling)


CANT_ASK = "No one can be asked at this step, so it stopped."


def asker(builder: _Builder, step: Step, started: str, it: list[int]) -> AskPerson | None:
    """How `step` puts a call to the person, or None where it can't wait for one."""
    if builder.unattended or not builder.ctx.can_wait_for_rules:
        return None
    # A step that also stops for a folder or a site runs again from its start; the yes to a call
    # still covers that same call.
    return partial(_ask, builder, step, started, it, set())


async def _ask(
    builder: _Builder, step: Step, started: str, it: list[int], allowed: set[str],
    tool: str, args: dict[str, Any], ruling: Ruling,
) -> None:  # fmt: skip
    """Pause the run on the call, as an approval step pauses it. The answer counts only for the
    call it was given for: a resume replays the step's earlier answers in order."""
    from .step_work import StepFailed, StepRecord, preview

    rules = builder.ctx.rules
    assert rules is not None
    text = json.dumps([tool, args], sort_keys=True, ensure_ascii=False, default=str)
    call_id = f"rule-{hashlib.sha256(text.encode()).hexdigest()[:24]}"
    if call_id in allowed:
        return
    pending = {"pending": {"tool": tool, "args": preview(args)}}
    request = {"step_id": step.id, "title": step.title, "message": ruling.message}
    while True:
        try:
            answer = runner.pause({**request, "call_id": call_id, **pending})
        except runner.Suspended:
            await builder.emit(StepRecord(step.id, "waiting", started, output=ruling.message,
                                          iteration=it, agent=pending))  # fmt: skip
            raise
        if isinstance(answer, dict) and answer.get("call_id") == call_id:
            break
    approved = answer.get("approved") is True
    rules.record(tool, args, ruling, approved)
    if not approved:
        note = str(answer.get("note") or "")
        raise StepFailed("Not approved" + (f": {note}" if note else ""), step_id=step.id,
                         declined=True)  # fmt: skip
    allowed.add(call_id)
    await builder.emit(StepRecord(step.id, "running", started_at=started, iteration=it))

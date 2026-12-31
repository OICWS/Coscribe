"""The person's own blocking rules on a call a run is about to make (decision 0103): their
PreToolUse hooks, the script policy's `forbidden` rules and the workspace's deny and ask rules.
The rules live above this package, so they come in through `StepContext.rules`, and every call a
step makes is put to them: a fixed tool or script step's here, an agent step's in
`AgentRequest.authorize`."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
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

    def approved(self, tool: str, args: dict[str, Any]) -> None:
        """The person said yes to a call a rule asked about, which is about to run."""
        ...

    def record(self, tool: str, args: dict[str, Any], ruling: Ruling, answer: bool | None) -> None:
        """Audit a fixed step's call that a rule stopped, or the person's answer to one."""
        ...


class _Builder(Protocol):
    ctx: StepContext
    unattended: bool
    # The question this run waits on, while its answer is still to be read.
    asked: dict[str, Any] | None

    async def emit(self, record: StepRecord) -> None: ...


CANT_ASK = "No one can be asked at this step, so it stopped."


async def obey(
    rules: PersonRules | None, ask: AskPerson | None, tool: str, args: dict[str, Any]
) -> None:
    """Raise StepFailed unless the person's rules let this call run."""
    from .step_work import StepFailed

    if rules is None:
        return
    ruling = await rules.check(tool, args) or (ask.waiting(tool, args) if ask else None)
    if ruling is None:
        return
    if ruling.action == "deny":
        rules.record(tool, args, ruling, None)
        raise StepFailed(ruling.message, blocked=True)
    if ask is None:
        rules.record(tool, args, ruling, None)
        raise StepFailed(f"{ruling.message} {CANT_ASK}", blocked=True)
    await ask.put(tool, args, ruling)


def asker(builder: _Builder, step: Step, started: str, it: list[int]) -> AskPerson | None:
    """How `step` puts a call to the person, or None where it can't wait for one."""
    if builder.unattended or not builder.ctx.can_wait_for_rules:
        return None
    return AskPerson(builder, step, started, it)


def rule_asked(asked: dict[str, Any] | None, call_id: str) -> str | None:
    """What a rule said when it put an agent's call to the person: only such a question carries
    no other reason."""
    pending = asked.get("pending") if asked and asked.get("call_id") == call_id else None
    if asked is None or pending is None or "asked_because" in pending:
        return None
    return str(asked["message"])


@dataclass(frozen=True)
class AskPerson:
    """Puts a step's call that a rule asks about to the person, as an approval step waits."""

    builder: _Builder
    step: Step
    started: str
    it: list[int]
    # A step that also stops for a folder or a site runs again from its start; the yes to a call
    # still covers that same call.
    allowed: set[str] = field(default_factory=set)

    @staticmethod
    def _id(tool: str, args: dict[str, Any]) -> str:
        text = json.dumps([tool, args], sort_keys=True, ensure_ascii=False, default=str)
        return f"rule-{hashlib.sha256(text.encode()).hexdigest()[:24]}"

    def waiting(self, tool: str, args: dict[str, Any]) -> Ruling | None:
        """The question the run already put about this call. Its answer decides, also when the
        rule that asked was changed or removed since."""
        asked = self.builder.asked
        if asked is None or asked.get("step_id") != self.step.id:
            return None
        if asked.get("call_id") != self._id(tool, args):
            return None
        return Ruling("ask", "workspace_settings", str(asked.get("message") or ""))

    async def put(self, tool: str, args: dict[str, Any], ruling: Ruling) -> None:
        """Pause the run on the call; return on a yes. The answer counts only for the call it was
        given for: a resume replays the step's earlier answers in order."""
        from .step_work import StepFailed, StepRecord, preview

        rules = self.builder.ctx.rules
        assert rules is not None
        call_id = self._id(tool, args)
        if call_id in self.allowed:
            return rules.approved(tool, args)
        step, emit = self.step, self.builder.emit
        pending = {"pending": {"tool": tool, "args": preview(args)}}
        request = {"step_id": step.id, "title": step.title, "message": ruling.message}
        while True:
            try:
                answer = runner.pause({**request, "call_id": call_id, **pending})
            except runner.Suspended:
                await emit(StepRecord(step.id, "waiting", self.started, output=ruling.message,
                                      iteration=self.it, agent=pending))  # fmt: skip
                raise
            if isinstance(answer, dict) and answer.get("call_id") == call_id:
                break
        self.builder.asked = None
        approved = answer.get("approved") is True
        rules.record(tool, args, ruling, approved)
        if not approved:
            note = str(answer.get("note") or "")
            raise StepFailed("Not approved" + (f": {note}" if note else ""), step_id=step.id,
                             declined=True)  # fmt: skip
        self.allowed.add(call_id)
        rules.approved(tool, args)
        await emit(StepRecord(step.id, "running", started_at=self.started, iteration=self.it))

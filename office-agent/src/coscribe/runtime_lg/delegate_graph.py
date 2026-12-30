"""Translate a delegate plan into graph turns and interruptions into proposed calls."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable, Sequence
from typing import Any, cast

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.tools import BaseTool
from langgraph.types import Command

from ..runtime import get_tool_metadata, redactor
from ..workflows import AgentCall, AgentOutput, AgentReply
from .agent import build_langgraph_agent, tool_name
from .agent_stream import RunRecord, stream_turn
from .delegate_progress import DelegateProgress
from .delegate_runner import DelegatePlan, DelegateRun
from .messages import extract_text, render_transcript_lg, serialize_history_for_ws_lg

logger = logging.getLogger(__name__)

# The model-call cap ends a run with langchain's own "Model call limits
# exceeded" message, which reports nothing of the work.
LIMIT_MESSAGE_PREFIX = "Model call limits exceeded"

_WRAP_UP_REQUEST = (
    "You've used all your steps, and nothing more will run: a file you didn't "
    "write below is not written. Report only what the record below shows you "
    "actually did and found, and say plainly what you didn't get to (for example "
    "\"I didn't write the file\"). Don't ask for more steps.\n\n{transcript}"
)
_WRAP_UP_TRANSCRIPT_CHARS = 60000


async def wrap_up(chat_model: Any, instructions: str, messages: list[Any]) -> str:
    """The report a run cut off by its step cap still owes its parent."""
    transcript = render_transcript_lg(messages[:-1])[-_WRAP_UP_TRANSCRIPT_CHARS:]
    reply = await chat_model.ainvoke(
        [
            SystemMessage(instructions),
            HumanMessage(_WRAP_UP_REQUEST.format(transcript=transcript)),
        ]
    )
    return extract_text(reply.content)


async def drive_graph(
    agent: Any,
    turn: Any,
    config: dict[str, Any],
    update: Callable[[Any], Awaitable[None]],
    stall: float,
    recorder: RunRecord,
    decisions: Callable[[Any], Awaitable[dict[str, Any]]],
) -> Any:
    running: set[str] = set()
    while True:
        await stream_turn(agent, turn, config, update, stall, running, recorder)
        state = await agent.aget_state(config)
        if not state.next:
            return state
        resume = await decisions(state)
        if not resume:
            raise RuntimeError("the sub-agent stopped partway with nothing to resume")
        turn = Command(resume=resume)


class GraphDelegate:
    def __init__(
        self,
        run: DelegateRun,
        plan: DelegatePlan,
        model: Any,
        selected: Sequence[Callable[..., Any] | BaseTool],
        defer_tools: bool,
        core_names: frozenset[str],
    ) -> None:
        self.run = run
        self.model = model
        self.config = {"configurable": {"thread_id": f"subagent-{plan.key}"}}
        self.redact = redactor(run.host.state_dir)
        self.risks = {
            tool_name(t): get_tool_metadata(cast(Callable[..., Any], t)).risk_category
            for t in selected
        }
        self.agent = build_langgraph_agent(
            model,
            selected,
            plan.instructions,
            extra_interrupt_tool_names=list(self.risks) if run.host.interrupt_all else (),
            max_turns=plan.max_steps,
            defer_tools=defer_tools and any(name not in core_names for name in self.risks),
            core_tool_names=core_names,
            effect_state=run.host.state_dir,
            redact=self.redact,
        )

    def transcript(self) -> list[dict[str, Any]]:
        state = self.agent.get_state(self.config)
        messages = list(state.values.get("messages", [])) if state.values else []
        return serialize_history_for_ws_lg(messages)

    async def execute(self, plan: DelegatePlan) -> AgentReply:
        progress = DelegateProgress(plan.key, self.redact)
        usage = progress.usage

        async def update(chunk: Any) -> None:
            if progress.update(chunk):
                await self.run.progress(plan.key, usage)

        async def decisions(state: Any) -> dict[str, Any]:
            resume = {}
            for pending in state.tasks:
                for interrupt in pending.interrupts:
                    answers = []
                    for i, request in enumerate(interrupt.value.get("action_requests", [])):
                        name = request["name"]
                        call = AgentCall(
                            f"{interrupt.id}:{i}",
                            name,
                            request.get("args") or {},
                            self.risks.get(name, "EXEC"),
                        )
                        pause = AgentReply(
                            "waiting",
                            plan.key,
                            call=call,
                            tokens=usage.tokens,
                            tool_calls=usage.tool_uses,
                        )
                        answers.append(await self.run.decide(pause))
                    resume[interrupt.id] = {"decisions": answers}
            return resume

        if plan.stall_seconds is None:
            raise ValueError("A graph delegate needs a stall limit")
        recorder = self.run.host.record_run(
            {"kind": "subagent", "task_id": plan.key, "model": self.run.record.model}
        )
        stopped = False
        try:
            turn = {"messages": [{"role": "user", "content": plan.task}]}
            state = await drive_graph(
                self.agent, turn, self.config, update, plan.stall_seconds, recorder, decisions
            )
        except asyncio.CancelledError:
            stopped = True
            raise
        except Exception as exc:
            recorder.failed(exc)
            raise
        finally:
            recorder.finish(stopped=stopped)
        messages = state.values.get("messages", []) if state.values else []
        reply = extract_text(getattr(messages[-1], "content", None)) if messages else ""
        if reply.startswith(LIMIT_MESSAGE_PREFIX):
            try:
                reply = await wrap_up(self.model, plan.instructions, messages)
            except Exception:
                logger.warning("sub-agent %s couldn't write its report", plan.key, exc_info=True)
                reply = f"(it used all {plan.max_steps} of its steps before finishing)"
        report = progress.report(reply or "(the sub-agent gave no reply)")
        return AgentReply(
            "done",
            plan.key,
            output=AgentOutput(report, None),
            tokens=usage.tokens,
            tool_calls=usage.tool_uses,
        )

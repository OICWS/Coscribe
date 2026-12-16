"""Opt-in scheduled read steps. The outer workflow still owns the attempt and its answers."""

from __future__ import annotations

import asyncio
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from langchain_core.messages import (
    AIMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
    message_chunk_to_message,
    messages_from_dict,
    messages_to_dict,
)
from langchain_core.tools import BaseTool, tool

from .. import tools
from ..runtime import redactor
from ..workflows import AgentCall, AgentOutput, AgentReply, AgentRequest
from .agent import _dispatch, model_calls_this_turn, tool_name
from .agent_stream import RunRecord
from .dsml_calls import repair_dsml_calls
from .messages import extract_text
from .subagents import wrap_up
from .token_limit import since_go_on, tokens_used
from .workflow_agent import _GO_ON, _SILENT_END_ERROR, _SILENT_END_NUDGE, WorkflowAgentRunner
from .workflow_sub_agents import activity

# A constant surface, independent of the step's permissions. No connectors or delegated tools.
_READS = frozenset({"Read", "Glob", "Grep", "FileInfo"})


def _fingerprint(plan: AgentRequest, model: str, names: list[str]) -> str:
    fields = [f.model_dump(mode="json") for f in plan.fields]
    data = [
        plan.version,
        plan.step_id,
        plan.instructions,
        plan.task,
        plan.tools,
        fields,
        plan.max_steps,
        plan.max_tokens,
        model,
        names,
    ]
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


async def python_runner(
    host: WorkflowAgentRunner, plan: AgentRequest, model: str, chat: Any
) -> PythonAgentRunner | None:
    key = hashlib.sha256(plan.key.encode()).hexdigest()
    path = host.state_dir / "workflow_agents" / f"{key}.python.json"
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        if host.executor != "python":
            return None
        record = None

    available = {
        tool_name(t): t
        for t in host._tools
        if tool_name(t) in _READS
        and host._risks[tool_name(t)] == "READ"
        and not isinstance(t, BaseTool)
    }
    if host.defer_tools:
        available = {name: t for name, t in available.items() if name in host.core_tool_names}
    eligible = (
        plan.tools
        and plan.fields
        and not plan.sub_agents
        and plan.review_as is None
        and set(plan.tools) <= available.keys()
    )
    if not eligible:
        if record is not None:
            raise ValueError("The scheduled step no longer has its original read tools.")
        return None

    fingerprint = _fingerprint(plan, model, list(available))
    if record is None:
        # A graph attempt already parked before the setting changed must stay on that graph.
        if await host.checkpointer.aget_tuple({"configurable": {"thread_id": plan.key}}):
            return None
        record = {"plan": fingerprint, "messages": messages_to_dict([HumanMessage(plan.task)])}
        tools.document_files.write_state_json(path, record, root=host.state_dir)
    elif record["plan"] != fingerprint:
        raise ValueError("The saved step differs from this attempt.")
    return PythonAgentRunner(host, path, record, model, chat, available)


class PythonAgentRunner:
    """The journal is the executor marker. The transcript carries usage and the next call index."""

    def __init__(
        self,
        host: WorkflowAgentRunner,
        path: Path,
        record: dict[str, Any],
        model: str,
        chat: Any,
        available: dict[str, Any],
    ) -> None:
        self.host, self.path, self.record = host, path, record
        self.model, self.chat = model, chat
        self.messages = messages_from_dict(record["messages"])
        self.tools = {name: tool(t) for name, t in available.items()}
        self.policies = _dispatch(
            list(available.values()), host.state_dir, redactor(host.state_dir)
        )

    def _save(self) -> None:
        self.record["messages"] = messages_to_dict(self.messages)
        tools.document_files.write_state_json(self.path, self.record, root=self.host.state_dir)

    async def __call__(self, plan: AgentRequest) -> AgentReply:
        recorder = self.host.record_run(
            {"kind": "workflow_agent", "step": plan.key, "model": self.model}
        )
        stopped = False
        try:
            if "terminal" not in self.record:
                try:
                    reply = await self._run(plan, recorder)
                except Exception as exc:
                    recorder.failed(exc)
                    reply = self._reply(plan, "failed", error=str(exc) or type(exc).__name__)
                if reply.status in ("waiting", "over_budget"):
                    return reply
                self.record["terminal"] = {
                    "error": reply.error,
                    "text": reply.output.text if reply.output else "",
                }
                self._save()
            end = self.record["terminal"]
            return self._reply(plan, "failed" if end["error"] else "done", **end)
        except asyncio.CancelledError:
            stopped = True
            raise
        finally:
            recorder.finish(stopped=stopped)

    def _reply(
        self,
        plan: AgentRequest,
        status: Any,
        *,
        text: str = "",
        error: str | None = None,
        call: AgentCall | None = None,
    ) -> AgentReply:
        done = activity(self.messages)
        return AgentReply(
            status,
            attempt=plan.key,
            error=error,
            call=call,
            output=AgentOutput.parse(text) if status == "done" else None,
            tool_calls=done.tool_calls,
            tokens=done.tokens,
            cached_tokens=done.cached_tokens,
            tools_used=list(done.tools_used),
        )

    async def _run(self, plan: AgentRequest, recorder: RunRecord) -> AgentReply:
        bound = self.chat.bind_tools(list(self.tools.values()))
        while True:
            last = self.messages[-1]
            if isinstance(last, AIMessage) and not last.tool_calls:
                text = extract_text(last.content)
                if text.strip():
                    return self._reply(plan, "done", text=text)
                if self.record.get("nudged"):
                    return self._reply(plan, "failed", error=_SILENT_END_ERROR)
                self.record["nudged"] = True
                self.messages.append(HumanMessage(_SILENT_END_NUDGE))
                self._save()
            if "batch" in self.record:
                waiting = await self._batch(plan, recorder)
                if waiting:
                    return self._reply(plan, "waiting", call=waiting)
            if (
                plan.max_tokens is not None
                and tokens_used(since_go_on(self.messages, _GO_ON)) >= plan.max_tokens
            ):
                if not (plan.go_on and self.record.get("budget")):
                    self.record["budget"] = True
                    self._save()
                    return self._reply(plan, "over_budget")
                self.record.pop("budget")
                self.messages.append(HumanMessage(_GO_ON))
                self._save()
            if model_calls_this_turn(self.messages) >= plan.max_steps:
                text = await wrap_up(self.chat, plan.instructions, [*self.messages, AIMessage("")])
                return self._reply(plan, "done", text=text)

            await self._model_turn(bound, plan, recorder)

    async def _model_turn(self, bound: Any, plan: AgentRequest, recorder: RunRecord) -> None:
        stream = bound.astream([SystemMessage(plan.instructions), *self.messages]).__aiter__()
        answer = None
        while True:
            try:
                chunk = await asyncio.wait_for(anext(stream), self.host.model_stall_seconds)
            except StopAsyncIteration:
                break
            recorder.count("messages", (chunk, {}))
            answer = chunk if answer is None else answer + chunk
        if answer is None:
            raise ValueError("The model returned no response.")
        response = message_chunk_to_message(answer)
        if not isinstance(response, AIMessage):
            raise ValueError("The step expected an assistant response.")
        msg = repair_dsml_calls(response)
        recorder.count("updates", {"model": {"messages": [msg]}})
        if msg.tool_calls:
            for i, call in enumerate(msg.tool_calls):
                if not call.get("id"):
                    call["id"] = f"step-{len(self.messages)}-{i}"
            self.record["batch"] = len(self.messages)
            self.record["answers"] = {}
        self.messages.append(msg)
        self._save()

    async def _batch(self, plan: AgentRequest, recorder: RunRecord) -> AgentCall | None:
        start = self.record["batch"]
        calls = self.messages[start].tool_calls
        answers = self.record["answers"]
        decisions = []
        for i in range(len(self.messages) - start - 1, len(calls)):
            raw = calls[i]
            name = raw["name"]
            call = AgentCall(f"{start}:{i}", name, raw["args"], self.host._risks.get(name, "EXEC"))
            if name not in self.tools:
                raise ValueError(f"{name} is unavailable to this read-only step.")
            if plan.answer and self.record.get("waiting") == call.call_id == plan.answer.get(
                "call_id"
            ):
                answers[call.call_id] = plan.answer
                self.record.pop("waiting")
                self._save()
            decision = await plan.authorize(
                call, answers.get(call.call_id), 0, self.host.pre_tool_use, self.host._reviewed
            )
            if decision is None:
                self.record["waiting"] = call.call_id
                self._save()
                return call
            decisions.append((raw, call, decision))
        for raw, call, decision in decisions:
            await asyncio.sleep(0)
            if decision.reason:
                self.host._audit(call, decision, answers.get(call.call_id, {}).get("asked_because"))
            if decision.action == "reject":
                result = ToolMessage(
                    content=decision.message or "Declined.",
                    status="error",
                    name=call.tool,
                    tool_call_id=raw["id"],
                )
            else:
                result = await self._dispatch(plan, raw)
            recorder.count("messages", (result, {}))
            self.messages.append(result)
            self._save()
        del self.record["batch"], self.record["answers"]
        self._save()
        return None

    async def _dispatch(self, plan: AgentRequest, raw: Any) -> ToolMessage:
        request = SimpleNamespace(
            tool_call=raw,
            state={"messages": self.messages},
            runtime=SimpleNamespace(config={"configurable": {"thread_id": plan.key}}),
        )

        async def invoke(index: int, current: Any) -> Any:
            if index == len(self.policies):
                return await self.tools[raw["name"]].ainvoke(current.tool_call)
            return await self.policies[index].awrap_tool_call(
                current, lambda call: invoke(index + 1, call)
            )

        result = await invoke(0, request)
        if not isinstance(result, ToolMessage):
            raise ValueError("The step expected a tool result.")
        return result

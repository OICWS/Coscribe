"""Tool dispatch after approval. Replays bypass execution, never the approval decision."""

from __future__ import annotations

import asyncio
import sqlite3
from pathlib import Path
from typing import Any

from langchain.agents.middleware import AgentState, before_agent
from langchain_core.messages import AIMessage, ToolMessage

from ..file_history import current_request
from ..runtime import ToolMetadata


class _RequestState(AgentState[Any], total=False):
    request_id: str
    thread_id: str


@before_agent(state_schema=_RequestState)
def remember_request(state: _RequestState, runtime: Any) -> dict[str, str] | None:
    # A separate checkpoint channel survives removal of the entire visible turn.
    owner = current_request.get()
    return {"thread_id": owner.chat, "request_id": owner.key} if owner else None


class ToolResultUncertain(RuntimeError):
    """An authorized tool returned, but its durable result could not be recorded."""

    reply_failure = "effect_uncertain"

    def __init__(self) -> None:
        super().__init__(
            "The action may already have happened, but its result could not be saved. "
            "Verify the outcome before retrying."
        )


def _complete(receipt: Any, result: ToolMessage) -> None:
    try:
        receipt.complete(result.model_dump_json())
    except (sqlite3.Error, OSError, ValueError, TypeError) as exc:
        raise ToolResultUncertain() from exc


class RecordedEffects:
    def __init__(self, state: Path, tools: dict[str, ToolMetadata]) -> None:
        self._state_dir = state
        self._effects = tools

    def _claim(self, request: Any) -> Any:
        call = request.tool_call
        metadata = self._effects.get(call["name"])
        if metadata is None or metadata.risk_category == "READ":
            return None
        thread = request.runtime.config["configurable"]["thread_id"]
        # The checkpointed reply survives an approval or restart. A later reply
        # can legitimately use the same provider call ID and arguments.
        reply_id = None
        if current_request.get() is not None:
            reply_id = next(
                m.id for m in reversed(request.state["messages"]) if isinstance(m, AIMessage)
            )
        return metadata.claim_effect(
            self._state_dir, thread, call["id"], call["name"], call["args"], reply_id=reply_id
        )

    @staticmethod
    def _replay(request: Any, receipt: Any) -> ToolMessage:
        if receipt.result is not None:
            return ToolMessage.model_validate_json(receipt.result)
        return ToolMessage(
            content="This action may already have happened. Verify the outcome before retrying.",
            name=request.tool_call["name"],
            tool_call_id=request.tool_call["id"],
            status="error",
        )

    def invoke(self, request: Any, handler: Any) -> Any:
        receipt = self._claim(request)
        if receipt is not None and not receipt.acquired:
            return self._replay(request, receipt)
        result = handler(request)
        if receipt is not None and isinstance(result, ToolMessage):
            _complete(receipt, result)
        return result

    async def ainvoke(self, request: Any, handler: Any) -> Any:
        if request.tool_call["name"] not in self._effects:
            return await handler(request)
        receipt = await asyncio.to_thread(self._claim, request)
        if receipt is not None and not receipt.acquired:
            return self._replay(request, receipt)
        result = await handler(request)
        if receipt is not None and isinstance(result, ToolMessage):
            await asyncio.to_thread(_complete, receipt, result)
        return result

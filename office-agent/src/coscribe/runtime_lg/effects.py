"""Tool dispatch after approval. Replays bypass execution, never the approval decision."""

from __future__ import annotations

import asyncio
import json
import sqlite3
from pathlib import Path
from typing import Any

from langchain.agents.middleware import AgentState, before_agent
from langchain_core.messages import AIMessage, ToolMessage

from .. import file_history
from ..runtime import ToolMetadata


class _RequestState(AgentState[Any], total=False):
    request_id: str
    thread_id: str


@before_agent(state_schema=_RequestState)
def remember_request(state: _RequestState, runtime: Any) -> dict[str, str] | None:
    # A separate checkpoint channel survives removal of the entire visible turn.
    owner = file_history.current_request.get()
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


def _coverage(result: Any, coverage: file_history.Coverage) -> Any:
    if (
        file_history.current_request.get() is None
        or coverage.writer not in file_history.ORDINARY
        or not isinstance(result, ToolMessage)
    ):
        return result
    coverage.outcome = result.status
    if result.status == "error":
        if not coverage.rows and not coverage.uncovered:
            return result
    elif coverage.saved and not coverage.uncovered:
        return result
    # A successful tool result alone cannot establish that earlier bytes are recoverable.
    notice = "File history may be incomplete. 文件历史可能不完整。"
    if coverage.omissions or not coverage.rows:
        details = ", ".join(coverage.omissions) or (
            f"{coverage.writer} (no recorded publication / 无发布记录)"
        )
        notice += f" Not covered / 未覆盖: {details}"
    if isinstance(result.content, str):
        try:
            value = json.loads(result.content)
        except ValueError:
            value = None
        if isinstance(value, dict):
            value["file_history"] = notice
            return result.model_copy(update={"content": json.dumps(value, ensure_ascii=False)})
    return result.model_copy(
        update={
            "content": [*result.content, notice]
            if isinstance(result.content, list)
            else result.content + "\n" + notice
        }
    )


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
        if file_history.current_request.get() is not None:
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
        with file_history.track(request.tool_call["name"]) as coverage:
            result = _coverage(handler(request), coverage)
        if receipt is not None and isinstance(result, ToolMessage):
            _complete(receipt, result)
        return result

    async def ainvoke(self, request: Any, handler: Any) -> Any:
        if request.tool_call["name"] not in self._effects:
            return await handler(request)
        receipt = await asyncio.to_thread(self._claim, request)
        if receipt is not None and not receipt.acquired:
            return self._replay(request, receipt)
        with file_history.track(request.tool_call["name"]) as coverage:
            result = _coverage(await handler(request), coverage)
        if receipt is not None and isinstance(result, ToolMessage):
            await asyncio.to_thread(_complete, receipt, result)
        return result

"""Pair a delegated model's calls with its results across streamed approval resumes."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.messages.notification import get_notification_metadata

from ..code_runtime import DelegateFailures
from .delegate_runner import DelegateUsage
from .messages import tool_result_value


class DelegateProgress:
    def __init__(self, key: str, redact: Callable[[str], str]) -> None:
        self.key = key
        self.usage = DelegateUsage()
        self.redact = redact
        self.failures = DelegateFailures()
        self._seen: set[str] = set()
        self._pending: dict[str, tuple[str, dict[str, Any]]] = {}

    def update(self, update: Any) -> bool:
        changed = False
        for node in update.values():
            if not isinstance(node, dict):
                continue
            for message in node.get("messages", []) or []:
                if isinstance(message, ToolMessage):
                    self._result(message)
                elif isinstance(message, AIMessage) and self._record(message):
                    changed = True
        if self.failures.reason:
            raise RuntimeError(f"Task {self.key}: {self.redact(self.failures.reason)}")
        return changed

    def _record(self, message: AIMessage) -> bool:
        # Approval middleware can re-emit the model message.
        key = message.id or "|".join(
            [str(call.get("id")) for call in message.tool_calls] + [str(message.content)]
        )
        if key in self._seen:
            return False
        self._seen.add(key)
        usage = message.usage_metadata
        if usage:
            self.usage.tokens += usage["total_tokens"]
        for call in message.tool_calls:
            self.usage.tool_uses += 1
            self.usage.last_tool = {"tool_name": call["name"], "arguments": call["args"]}
            self._pending[str(call.get("id"))] = call["name"], call["args"]
        return True

    def _result(self, message: ToolMessage) -> None:
        call = self._pending.pop(message.tool_call_id, None)
        if not call:
            return
        name, args = call
        value = tool_result_value(message.content)
        meta = get_notification_metadata(message)
        denied = bool(meta and meta.get("data", {}).get("decision") == "reject")
        error = str(value) if message.status == "error" else None
        if isinstance(value, dict):
            if value.get("timed_out"):
                error = "Timed out: " + str(value.get("stderr") or "")
            elif value.get("exit_code") not in (0, None) or value.get("blocked_write"):
                error = str(value.get("stderr") or value.get("stdout") or value)
                denied = denied or bool(value.get("blocked_write"))
        self.failures.observe(name, args, error, denied=denied, output=str(value))

    def report(self, reply: str) -> str:
        evidence = self.failures.outcomes()
        return f"{reply}\n{self.redact(evidence)}" if evidence else reply

"""Middleware for the request and response at a single model-call boundary."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from typing import Any

from langchain.agents.middleware import AgentMiddleware
from langchain_core.messages import AIMessage

from .dsml_calls import repair_model_response
from .messages import timed_reply, without_reply_times
from .model_recovery import ModelRecovery


def _completed_response(_request: Any, response: Any) -> Any:
    repaired = repair_model_response(response)
    if isinstance(repaired, AIMessage):
        return timed_reply(repaired)
    return replace(repaired, result=[timed_reply(m) for m in repaired.result])


def model_tail(
    patch: Callable[..., AgentMiddleware],
    request_notes: Callable[[Any], Any] | None,
    on_context: Callable[[Any, Any], Any] | None,
    recover_model_stream: bool,
) -> list[AgentMiddleware]:
    middleware: list[AgentMiddleware] = []
    if request_notes is not None:
        middleware.append(patch(request_notes, reads_files=True))
    if on_context is not None:
        middleware.append(patch(response=on_context))
    middleware.append(patch(without_reply_times, _completed_response))
    if recover_model_stream:
        middleware.append(ModelRecovery())
    return middleware

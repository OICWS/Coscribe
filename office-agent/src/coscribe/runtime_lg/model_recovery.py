"""Retry only an interrupted model invocation, never the graph or its tools."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import uuid4

import httpx
import httpx2
from langchain.agents.middleware import AgentMiddleware, ModelRetryMiddleware
from langchain_core.exceptions import IncompleteStreamError
from langchain_core.messages import AIMessage
from langgraph.config import get_stream_writer
from langgraph.errors import GraphBubbleUp

from .tool_deferral import retry_with_found_tools


@dataclass(frozen=True)
class ModelAttempt:
    key: str
    reset: bool = False


class ModelReplyInterrupted(RuntimeError):
    """The bounded retry of the current model invocation also failed."""

    reply_failure = "interrupted"


class ModelReplyIncomplete(RuntimeError):
    """The provider explicitly ended a response before it was complete."""

    def __init__(self, code: str) -> None:
        self.reply_failure = code
        reason = {
            "length": "the model reached its output limit",
            "context_exceeded": "the model exceeded its context limit",
            "content_filter": "the provider stopped the response",
            "error": "the provider reported a failed response",
            "incomplete": "the provider ended the response incomplete",
            "suspended": "the provider suspended the response",
            "invalid_tool_call": "the provider reported an invalid tool call",
            "inconsistent": "the provider returned both a refusal and a tool call",
        }[code]
        super().__init__(f"The reply stopped because {reason}.")


class _RetryableCut(Exception):
    """Only a failure originating within the actual model handler is retryable."""


def _interrupted(exc: Exception) -> bool:
    if isinstance(
        exc,
        (
            IncompleteStreamError,
            TimeoutError,
            httpx.ReadError,
            httpx.ReadTimeout,
            httpx.RemoteProtocolError,
            httpx.CloseError,
            httpx2.ReadError,
            httpx2.ReadTimeout,
            httpx2.RemoteProtocolError,
            httpx2.CloseError,
        ),
    ):
        return True
    # The SDK wraps an actual I/O failure. Do not mistake connection,
    # proxy, authentication or request errors for an interrupted reply.
    from openai import APIConnectionError, APITimeoutError

    if isinstance(exc, APITimeoutError):
        return True
    if isinstance(exc, APIConnectionError) and isinstance(exc.__cause__, Exception):
        return _interrupted(exc.__cause__)
    return False


_GEMINI_FAILURES = {
    "MAX_TOKENS": "length",
    "SAFETY": "content_filter",
    "RECITATION": "content_filter",
    "BLOCKLIST": "content_filter",
    "PROHIBITED_CONTENT": "content_filter",
    "SPII": "content_filter",
    "IMAGE_SAFETY": "content_filter",
    "IMAGE_PROHIBITED_CONTENT": "content_filter",
    "IMAGE_RECITATION": "content_filter",
    "MALFORMED_FUNCTION_CALL": "invalid_tool_call",
    "UNEXPECTED_TOOL_CALL": "invalid_tool_call",
    "LANGUAGE": "incomplete",
    "OTHER": "incomplete",
    "NO_IMAGE": "incomplete",
    "IMAGE_OTHER": "incomplete",
    "FINISH_REASON_UNSPECIFIED": "incomplete",
}


def _is_gemini(model: Any) -> bool:
    return any(cls.__module__.startswith("langchain_google_genai") for cls in type(model).__mro__)


def _explicit_incomplete(response: Any, *, gemini: bool = False) -> str | None:
    messages = [response] if isinstance(response, AIMessage) else response.result
    for message in messages:
        if not isinstance(message, AIMessage):
            continue
        info = message.response_metadata
        if gemini and (reason := _GEMINI_FAILURES.get(str(info.get("finish_reason")))):
            return reason
        normalized = info.get("normalized_finish_reason")
        if normalized == "length":
            return "length"
        if normalized == "context_exceeded":
            return "context_exceeded"
        if normalized == "content_filter":
            return "content_filter"
        if normalized == "error":
            return "error"
        if info.get("finish_reason") in ("incomplete", "failed"):
            return "incomplete"
        if info.get("finish_state") == "suspended":
            return "suspended"
        if normalized == "refusal" and message.tool_calls:
            return "inconsistent"
    return None


def _stopped_text(message: AIMessage) -> bool:
    info = message.response_metadata
    return (
        info.get("model_provider") == "openai"
        and info.get("finish_reason") == info.get("normalized_finish_reason") == "stop"
        and isinstance(message.content, str)
        and not message.tool_calls
        and not message.invalid_tool_calls
        and not any(
            message.additional_kwargs.get(key)
            for key in ("tool_calls", "function_call", "refusal", "audio")
        )
    )


def _unexplained_output(message: AIMessage) -> bool:
    usage: dict[str, Any] = dict(message.usage_metadata or {})
    output = usage.get("output_tokens")
    details = usage.get("output_token_details") or {}
    reasoning = details.get("reasoning")
    if type(output) is not int or type(reasoning) is not int or not 0 <= reasoning <= output:
        return False
    if any(value for key, value in details.items() if key != "reasoning"):
        return False
    raw = message.response_metadata.get("token_usage") or {}
    raw_details = raw.get("completion_tokens_details") or {}
    if any(value for key, value in raw_details.items() if key != "reasoning_tokens"):
        return False
    text = message.content
    if not isinstance(text, str):
        return False
    # Bytes deliberately overestimate token counts for byte-based tokenizers.
    # Leave room for special tokens too; missing or ambiguous accounting is
    # not evidence of a lost reply.
    return output > reasoning + len(text.encode("utf-8", errors="surrogatepass")) + 16


def _lost_output(response: Any) -> bool:
    messages = [response] if isinstance(response, AIMessage) else response.result
    return (
        len(messages) == 1
        and isinstance(message := messages[0], AIMessage)
        and _stopped_text(message)
        and _unexplained_output(message)
    )


class ModelRecovery(AgentMiddleware):
    def __init__(self) -> None:
        super().__init__()
        # The library retries its model handler, not the graph. Never use
        # on_failure="continue": it would manufacture a completed AI reply.
        self._retry = ModelRetryMiddleware(
            max_retries=1,
            retry_on=(_RetryableCut,),
            on_failure="error",
            initial_delay=0.1,
            jitter=False,
        )

    async def awrap_model_call(self, request: Any, handler: Any) -> Any:
        writer = get_stream_writer()
        retry_request: Any = None

        async def attempt(current: Any) -> Any:
            nonlocal retry_request
            key = uuid4().hex
            writer(ModelAttempt(key))
            try:
                response = await handler(retry_request if retry_request is not None else current)
            except GraphBubbleUp:
                raise
            except Exception as exc:
                writer(ModelAttempt(key, reset=True))
                if _interrupted(exc):
                    raise _RetryableCut() from exc
                raise
            if reason := _explicit_incomplete(response, gemini=_is_gemini(current.model)):
                writer(ModelAttempt(key, reset=True))
                raise ModelReplyIncomplete(reason)
            if _lost_output(response):
                writer(ModelAttempt(key, reset=True))
                retry_request = retry_with_found_tools(current)
                raise _RetryableCut()
            return response

        try:
            return await self._retry.awrap_model_call(request, attempt)
        except _RetryableCut as exc:
            raise ModelReplyInterrupted(
                "The model reply was interrupted again after one retry. "
                "Earlier completed work was kept; the unfinished reply was discarded."
            ) from exc

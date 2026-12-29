"""Resolve provider and model IDs to their LangChain chat adapters."""

from __future__ import annotations

import os
import uuid
from collections.abc import AsyncIterator
from typing import Any

from langchain_core.language_models.fake_chat_models import FakeListChatModel
from pydantic import SecretStr

from ..runtime import request_headers
from ..runtime.models import model_info

# langchain-openai (1.2+) ends a stream after 120 s without a parsed chunk,
# and SSE keep-alives don't count. DeepSeek queues a request at peak load by
# sending only keep-alives for up to 10 minutes, so a healthy turn died with
# the library's own advice shown as the error (bug 47 in #1609). A dead
# connection still ends: the openai SDK's read timeout and the provider's own
# limit cover it.
NO_CHUNK_TIMEOUT = None


def resolve_chat_model(
    model: str, custom_providers: dict[str, dict[str, str]] | None = None
) -> Any:
    """Return a LangChain BaseChatModel for a "provider:model" string.

    Custom connections use the settings returned by load_custom_providers, or by
    `providers_for_session` for a conversation's own; a "{session_id}" still in a header gets an
    id drawn for this model alone.
    """
    if not model:
        # No provider is added yet. A conversation still opens; the chat socket keeps a message
        # from reaching this, and anything else that asks gets told what to do.
        return FakeListChatModel(
            responses=["No model is set up yet: add one in Settings > Providers."]
        )
    if ":" not in model:
        raise ValueError(f'model must be a "provider:model" string, got {model!r}')
    provider_key, model_name = model.split(":", 1)
    custom_providers = custom_providers or {}

    if provider_key in custom_providers:
        return _custom_chat_model(model_name, custom_providers[provider_key])
    if provider_key == "anthropic":
        return _anthropic_chat_model(model_name)
    if provider_key == "gemini":
        from langchain_google_genai import ChatGoogleGenerativeAI

        # NOT forcing transport="rest" anymore -- see git history for
        # why that was tried and reverted. Short version: it was based
        # on an incomplete diagnosis (assumed gRPC doesn't respect
        # HTTP_PROXY/HTTPS_PROXY reliably), which turned out to be
        # wrong -- gRPC's own docs confirm native support for
        # authenticated CONNECT proxies via these exact env vars
        # (RFC7617 Basic auth, username:password embedded in the URL,
        # same format this project's own .env convention already uses).
        # The real bug behind the original corporate-proxy hang was
        # `.env` not overriding an already-set OS environment variable
        # (python-dotenv's own override=False default -- see cli.py's
        # _load_settings), fixed separately. Forcing transport="rest"
        # instead traded that for a real bug in this SDK version's own
        # REST-async streaming path -- live-hit: "TypeError: object
        # ResponseIterator can't be used in 'await' expression" --
        # `langchain_google_genai`'s own retry-wrapping helper awaits
        # the return value of a streaming call as if it were a plain
        # coroutine, when a streaming REST call actually returns an
        # async-iterable object directly. That's an unusual, lightly-
        # exercised combination (most users hit either plain gRPC or a
        # genuinely custom Vertex endpoint, not "force REST against the
        # real default Gemini Developer API endpoint"). Reverting to
        # the plain default lets async calls use grpc_asyncio again,
        # the library's own best-tested path, now that the actual root
        # cause (.env not applying) is fixed at the source.
        #
        # max_retries=2, not the library's own default of 6: a live,
        # user-reported bug, root-caused by reading
        # langchain_google_genai's own retry decorator (chat_models.py,
        # _create_retry_decorator) -- it retries ResourceExhausted (a
        # quota error) with the same exponential backoff as a genuinely
        # transient one, up to ~60s of total waiting across 6 attempts.
        # A daily-quota-exhausted account will not recover within that
        # window no matter how many times it's retried, so those 6
        # attempts are pure dead time -- and during all of it, nothing
        # in this app can interrupt the call (session.py's stop flag is
        # only checked between already-yielded stream chunks, none of
        # which exist while stuck inside this retry loop), so the user
        # sees a spinner that won't stop and a model switch that
        # silently has no effect on the stuck turn. Two attempts keeps
        # a little real benefit for an actually-transient 429/503
        # (~1-2s of backoff) while capping the worst case at a few
        # seconds instead of over a minute. Previously observed and
        # documented (not fixed) in this exact shape -- see this
        # package's own README.md, "burning through most of a run's
        # remaining budget on one 429 before the process gave up."
        return ChatGoogleGenerativeAI(model=model_name, max_retries=2, require_finish_signal=True)
    if provider_key == "openai":
        return _openai_chat_model(model_name)

    raise ValueError(f"Unsupported provider {provider_key!r}.")


def _openai_chat_model(model_name: str) -> Any:
    from langchain_openai import ChatOpenAI as BaseChatOpenAI

    class ChatOpenAI(BaseChatOpenAI):
        def _reasoning_tools(self, payload: dict[str, Any]) -> bool:
            # LangChain chooses the streaming endpoint before building the payload, when
            # effort can still be on the conversation's model rather than in the kwargs.
            return (
                self.use_responses_api is None
                and self.model_name.startswith(("gpt-5.5", "gpt-5.6"))
                and bool(payload.get("tools"))
                and payload.get("reasoning_effort", self.reasoning_effort) not in (None, "none")
            )

        def _use_responses_api(self, payload: dict[str, Any]) -> bool:
            return super()._use_responses_api(payload) or self._reasoning_tools(payload)

        def _get_request_payload(self, input_: Any, **kwargs: Any) -> dict[str, Any]:
            if self._reasoning_tools(kwargs):
                kwargs.setdefault("store", False)
            payload = super()._get_request_payload(input_, **kwargs)
            # A model_copy for review or workflow drafting bypasses constructor validation.
            # Only apply a native-provider capability here; a compatible gateway may differ.
            if payload.get("temperature") == 0:
                info = model_info(self.model_name, provider="openai")
                supports = info.zero_temperature if info is not None else None
                if supports is False or (
                    supports is None and self.model_name.startswith("gpt-6-luna")
                ):
                    # Preserve the previously supported Luna aliases absent from the catalog.
                    del payload["temperature"]
            return payload

    # An environment override can point even the built-in provider at a compatible gateway.
    gateway = os.getenv("OPENAI_API_BASE") or os.getenv("OPENAI_BASE_URL")
    adapter = BaseChatOpenAI if gateway else ChatOpenAI
    model = adapter(model=model_name, stream_chunk_timeout=NO_CHUNK_TIMEOUT)
    if gateway:
        _check_chat_streams(model.async_client)
        _check_responses_streams(model.root_async_client.responses)
    return model


def _anthropic_chat_model(model_name: str) -> Any:
    """Messages can report input and cache counts only at message_start."""
    from langchain_anthropic import ChatAnthropic as BaseChatAnthropic
    from langchain_core.messages.ai import subtract_usage

    # Effort and picture support identify this adapter by its class name.
    class ChatAnthropic(BaseChatAnthropic):
        def _make_message_chunk_from_anthropic_event(
            self, event: Any, *, block_start_event: Any = None, stream_usage: bool = True, **kw: Any
        ) -> tuple[Any, Any]:
            # Both LangChain loops pass the converter's second result back on this stream alone.
            # Keep the original block intact even when two streams share the same model.
            block, usage, reported = block_start_event or (None, None, None)
            if stream_usage and event.type == "message_start":
                usage = getattr(event.message, "usage", None)
            elif stream_usage and event.type == "message_delta":
                if (delta := getattr(event, "usage", None)) is not None:
                    missing = {}
                    for key in (
                        "input_tokens",
                        "cache_read_input_tokens",
                        "cache_creation_input_tokens",
                        "output_tokens",
                    ):
                        previous = getattr(usage, key, None)
                        if previous is not None and getattr(delta, key, None) is None:
                            missing[key] = previous
                    usage = delta.model_copy(update=missing)
                # The adapter would turn missing counts into zero. Let it calculate
                # total input (including both kinds of cache tokens) once we know both.
                stream_usage = all(
                    getattr(usage, key, None) is not None
                    for key in ("input_tokens", "output_tokens")
                )
                if stream_usage:
                    event = event.model_copy(update={"usage": usage})

            chunk, block = super()._make_message_chunk_from_anthropic_event(
                event, block_start_event=block, stream_usage=stream_usage, **kw
            )
            if chunk is not None and chunk.usage_metadata is not None:
                # Messages reports cumulative totals. LangChain adds the chunks.
                current = chunk.usage_metadata
                chunk.usage_metadata = subtract_usage(current, reported)
                reported = current
            return chunk, (block, usage, reported)

    return ChatAnthropic(model_name=model_name, timeout=None, stop=None, require_finish_signal=True)


def _custom_chat_model(model_name: str, config: dict[str, str]) -> Any:
    from langchain_openai import ChatOpenAI

    # Sent as the client's own headers, never in a prompt or a tool's schema.
    headers = request_headers(config, uuid.uuid4().hex) or None
    api_format = config.get("api_format")
    if api_format == "azure":
        from langchain_openai import AzureChatOpenAI
        from openai import DefaultAsyncHttpxClient, DefaultHttpxClient

        azure_model = AzureChatOpenAI(
            azure_endpoint=config["base_url"],
            azure_deployment=model_name,
            model=model_name,
            api_version=config["api_version"],
            api_key=SecretStr(config["api_key"]),
            azure_ad_token=None,
            base_url=None,
            use_responses_api=False,
            # Passing http clients turns off LangChain's automatic streamed usage for Azure.
            stream_usage=True,
            # A redirect could forward Azure's custom API-key header to a different host.
            http_client=DefaultHttpxClient(follow_redirects=False),
            http_async_client=DefaultAsyncHttpxClient(follow_redirects=False),
            default_headers=headers,
            stream_chunk_timeout=NO_CHUNK_TIMEOUT,
        )
        _check_chat_streams(azure_model.async_client)
        return azure_model
    if api_format == "responses":
        return ChatOpenAI(
            model=model_name,
            base_url=config["base_url"],
            api_key=SecretStr(config["api_key"]),
            use_responses_api=True,
            require_finish_signal=True,
            store=False,
            default_headers=headers,
            stream_chunk_timeout=NO_CHUNK_TIMEOUT,
        )
    model_class = _deepseek_chat_model_class() if _is_deepseek(config["base_url"]) else ChatOpenAI
    model = model_class(
        model=model_name,
        base_url=config["base_url"],
        api_key=SecretStr(config["api_key"]),
        # ChatOpenAI only auto-enables streamed usage_metadata when
        # base_url is unset (the real OpenAI endpoint) -- confirmed by
        # reading langchain_openai's own __init__ (its auto-enable
        # condition checks base_url is None). Any custom
        # OpenAI-compatible provider (DeepSeek, Kimi, GLM, ...) always
        # sets base_url, so without this explicit flag the usage bar
        # (conversation/session.py's _stream_turn) would silently never populate
        # for these providers specifically, unlike gemini:/anthropic:/
        # openai: -- see runtime_lg/README.md's "usage bar" section.
        stream_usage=True,
        use_responses_api=False if api_format == "chat_completions" else None,
        default_headers=headers,
        stream_chunk_timeout=NO_CHUNK_TIMEOUT,
    )
    _check_chat_streams(model.async_client)
    if api_format != "chat_completions":
        _check_responses_streams(model.root_async_client.responses)
    return model


def _check_chat_streams(completions: Any) -> None:
    """A compatible server may send only [DONE]. The SDK consumes it before
    LangChain sees the chunks, making a dropped connection look identical."""
    from langchain_core.exceptions import IncompleteStreamError
    from openai import AsyncStream
    from openai._streaming import ServerSentEvent
    from openai.types.chat import ChatCompletionChunk

    class ChatStream(AsyncStream[ChatCompletionChunk]):
        _done = False

        async def _iter_events(self) -> AsyncIterator[ServerSentEvent]:
            async for event in super()._iter_events():
                if event.data.rstrip() == "[DONE]":
                    self._done = True
                yield event

        async def __stream__(self) -> AsyncIterator[ChatCompletionChunk]:
            finished = False
            async for chunk in super().__stream__():
                if chunk.choices:
                    choice = chunk.choices[0]
                    reason = choice.finish_reason
                    if choice.index in (0, None) and isinstance(reason, str) and reason.strip():
                        finished = True
                yield chunk
            # Usage can follow the finish reason. Check only normal exhaustion
            # so Stop and transport errors propagate through the SDK unchanged.
            if not finished and not self._done:
                raise IncompleteStreamError()

    # The generated completions resource supplies stream_cls itself. Only
    # this model's async resource needs the guard, never the shared HTTP pool.
    post = completions._post

    async def checked_post(path: str, **kwargs: Any) -> Any:
        if path == "/chat/completions" and kwargs.get("stream"):
            kwargs["stream_cls"] = ChatStream
        return await post(path, **kwargs)

    completions._post = checked_post


def _check_responses_streams(responses: Any) -> None:
    """Auto-routed gateway Responses need a reply terminal, not a finished item."""
    from langchain_core.exceptions import IncompleteStreamError
    from openai import AsyncStream
    from openai.types.responses import ResponseStreamEvent

    class ResponsesStream(AsyncStream[ResponseStreamEvent]):
        async def __stream__(self) -> AsyncIterator[ResponseStreamEvent]:
            finished = False
            async for event in super().__stream__():
                if event.type in (
                    "response.completed",
                    "response.incomplete",
                    "response.failed",
                    "error",
                ):
                    finished = True
                yield event
            if not finished:
                raise IncompleteStreamError()

    # An explicit server failure or incomplete result has its own terminal
    # semantics; only normal exhaustion without a reply terminal is a cut.
    post = responses._post

    async def checked_post(path: str, **kwargs: Any) -> Any:
        if path == "/responses" and kwargs.get("stream"):
            kwargs["stream_cls"] = ResponsesStream
        return await post(path, **kwargs)

    responses._post = checked_post


def with_prompt_cache_key(model: Any, key: str) -> Any:
    """OpenAI routes requests that share a prompt_cache_key to the same
    cache, so one key per conversation keeps its growing prefix warm
    (Codex sends its session id the same way). Only OpenAI's own endpoint:
    an OpenAI-compatible provider may reject a parameter it doesn't know."""
    from langchain_openai import ChatOpenAI

    if not isinstance(model, ChatOpenAI) or model.openai_api_base is not None:
        return model
    return model.model_copy(
        update={"model_kwargs": {**model.model_kwargs, "prompt_cache_key": key}}
    )


def for_conversation(
    model: Any,
    thread_id: str | None,
    effort: str,
    model_string: str = "",
    custom_providers: dict[str, Any] | None = None,
) -> tuple[Any, str | None, tuple[str, ...] | None]:
    """`model` as one conversation runs it: at its effort level, with that conversation's
    prompt-cache key. A connection check passes None for the thread. Also return the effective
    level and those offered (None for both when the model takes none). `model_string` and
    `custom_providers` find it in the bundled catalog."""
    from .effort import catalog_levels, with_effort

    catalog = catalog_levels(model_string, custom_providers or {}) if model_string else None
    model, runs_as, levels = with_effort(model, effort, catalog)
    if thread_id is not None:
        model = with_prompt_cache_key(model, thread_id)
    return model, runs_as, levels


def keeps_tool_list_fixed(model: str, custom_providers: dict[str, dict[str, str]]) -> bool:
    """Whether every built-in tool should be bound from the first request
    instead of found through ToolSearch.

    Binding all ~115 built-ins up front costs ~35k more tokens per request,
    which only pays off where a cache hit is nearly free and the window is
    large: DeepSeek charges 2% of a miss for a hit (deepseek-flash, ¥0.02
    vs ¥1 per 1M, checked 2026-10-05) and has a 1M-token window. The
    list stays fixed either way; this only decides how much of it is sent."""
    provider_key = model.split(":", 1)[0]
    return _is_deepseek(custom_providers.get(provider_key, {}).get("base_url", ""))


def _is_deepseek(base_url: str) -> bool:
    from urllib.parse import urlparse

    host = urlparse(base_url).hostname or ""
    return host == "deepseek.com" or host.endswith(".deepseek.com")


def _deepseek_chat_model_class() -> Any:
    """ChatOpenAI that keeps DeepSeek's `reasoning_content` and sends it
    back with each assistant message, which langchain-openai drops.

    DeepSeek requires it on every request that carries tools. Without it
    the server renders the previous turn differently once a new user
    message arrives, so each turn re-read the conversation uncached:
    measured, 10,478 of 11,246 prompt tokens missed at the next turn
    without it, 191 with it (ROADMAP Phase 8ck)."""
    from langchain_core.messages import AIMessage
    from langchain_openai import ChatOpenAI

    class ChatDeepSeek(ChatOpenAI):
        def _convert_chunk_to_generation_chunk(
            self,
            chunk: dict[str, Any],
            default_chunk_class: type,
            base_generation_info: dict[str, Any] | None,
        ) -> Any:
            generation = super()._convert_chunk_to_generation_chunk(
                chunk, default_chunk_class, base_generation_info
            )
            choices = chunk.get("choices") or [{}]
            reasoning = (choices[0].get("delta") or {}).get("reasoning_content")
            if generation is not None and reasoning:
                generation.message.additional_kwargs["reasoning_content"] = reasoning
            return generation

        def _create_chat_result(
            self, response: Any, generation_info: dict[str, Any] | None = None
        ) -> Any:
            result = super()._create_chat_result(response, generation_info)
            response_dict = response if isinstance(response, dict) else response.model_dump()
            for generation, choice in zip(
                result.generations, response_dict.get("choices") or [], strict=False
            ):
                reasoning = (choice.get("message") or {}).get("reasoning_content")
                if reasoning:
                    generation.message.additional_kwargs["reasoning_content"] = reasoning
            return result

        def _get_request_payload(
            self, input_: Any, *, stop: list[str] | None = None, **kwargs: Any
        ) -> dict[str, Any]:
            payload = super()._get_request_payload(input_, stop=stop, **kwargs)
            messages = self._convert_input(input_).to_messages()
            for message, sent in zip(messages, payload.get("messages", []), strict=False):
                reasoning = message.additional_kwargs.get("reasoning_content")
                if isinstance(message, AIMessage) and reasoning:
                    sent["reasoning_content"] = reasoning
            return payload

    return ChatDeepSeek

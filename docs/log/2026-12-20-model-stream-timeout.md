# A slow or dropped model stream no longer ends a turn with a raw library error (shipped)

Why: bug 47 in #1609. `langchain-openai` 1.2 added `stream_chunk_timeout` (120 s, and SSE
keep-alives don't reset it). At peak load DeepSeek queues a streaming request by sending only
keep-alives, for up to 10 minutes, so healthy turns died and the chat showed the library's
advice about constructor arguments and environment variables in red.

## Shipped
- `runtime_lg/providers.py` builds every OpenAI-compatible model (built-in `openai:`, custom
  Chat Completions, Responses, Azure and the DeepSeek subclass) with `stream_chunk_timeout=None`,
  whatever `LANGCHAIN_OPENAI_STREAM_CHUNK_TIMEOUT_S` says. The `langchain-openai` floor is 1.2.0,
  the first version with the argument.
- A turn that fails on a timeout or a connection dropped once it was up (`TimeoutError`,
  `openai.APITimeoutError`, and `httpx`/`httpx2` timeouts, read/write/close errors and
  `RemoteProtocolError`, also when the openai SDK wraps them in `APIConnectionError`) sends an
  `error` event with an empty message: the page leaves the working state and shows no line, and
  sending again starts a new request. A refused connect, a proxy error, a bad URL or a malformed
  request still shows its message, since only a setting fixes it. The failure is logged with its
  traceback either way.
- `tests/test_model_stream_timeout.py`; it fails on `main` and passes here.

## Not verified
- A real DeepSeek request queued past 120 s at peak hours was not reproduced; the tests use a
  scripted failure.
- The Windows desktop app was not run; CI's Windows jobs cover the Python side.

## Follow-ups
- Sub-agents and workflow agent steps still stop a model call after 180 s without a chunk
  (`runtime_lg/agent_stream.py`, `MODEL_STALL_SECONDS`), so a DeepSeek queue longer than that
  still ends them.
- A stream cut after some output isn't retried, since its first part is already on screen.

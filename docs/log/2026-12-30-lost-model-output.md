# Recover stopped replies with unexplained output (Bug 428)

Why: an OpenAI-compatible gateway can report a normal stop without delivering
all of the model's output. An empty reply or opening sentence must not falsely
finish the user's work.

## Shipped
- Only an explicit plain-text normal stop with no tool calls and explicit,
  consistent reasoning/output counts qualifies. The unreconciled count must
  exceed the visible UTF-8 byte count plus a margin for special tokens.
  Missing or ambiguous accounting is not treated as evidence.
- Reuse the existing single model-only retry and discard the failed attempt's
  visible fragments. Where available, temporarily declare only the real
  graph tools from the latest successful full ToolSearch results of the
  current request. Otherwise replay the unchanged request.
- Keep the same model session, previous messages, graph and approval gates.
  If the retry also fails, report the unfinished reply instead of success.

## Verification
- A synthetic HTTP transport exercises the actual custom Chat Completions
  adapter, both streaming and non-streaming. It compares exact replay with
  one retry declaration, verifies the ordinary request is restored after
  recovery, and checks completed work and approval handling. It also covers
  a lost final reply after the searched tool has already completed: its
  result survives both successful recovery and exhaustion.
- The replay fixture models loss that persists until the searched tool is
  declared. This verifies the recovery mechanism, not provider efficacy.
  The extra declaration may invalidate the retry's cached prefix; subsequent
  requests use the original tool list. No cache use was measured.

## Not verified
- Live provider behavior and cache hit rate, and native desktop behavior.
- This change is in the interactive model-recovery middleware; delegated and
  workflow recovery are not changed or verified.
- Providers without reliable reasoning/output accounting cannot be classified
  by this heuristic. The locked Chat Completions SDK retains audio and
  reasoning counts in streaming metadata, but omits prediction and arbitrary
  extension counts. Non-streaming raw token usage can expose these; the
  recovery guard excludes them when visible. Streamed counts that the SDK
  does not expose cannot be distinguished from an unexplained output gap;
  such provider-specific accounting remains unsupported.

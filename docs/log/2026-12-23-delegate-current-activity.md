# A background agent's card stops saying "Searching the web" once the search returned (shipped)

Why: Bug 384 (#1898). A sub-agent's record held only its latest call, so its card kept showing
that call, with the moving highlight, until the whole task ended.

## Shipped
- `DelegateUsage` (`runtime_lg/delegate_runner.py`) tracks the calls without a result by id, and
  the task record gains `current_tool`: the newest of them, or null while the model thinks. A
  result, an error or a refusal now also refreshes the card. The same holds for code tasks.
- The Background tasks card reads `current_tool` and says "Thinking" when it is null.
- `last_tool` is unchanged. ListAgents and CheckAgent leave `current_tool` out, because for a
  running task it repeats `last_tool`'s arguments.

## Not verified
- The Windows desktop app.

## Follow-ups
- None.

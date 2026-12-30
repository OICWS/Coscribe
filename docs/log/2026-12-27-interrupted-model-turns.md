# Chat records count interrupted requests and reject incomplete replies (shipped)

A model request could end before the chat received a reply. Its turn record
could then omit the request or show zero tokens when usage was unknown.

## Shipped
- The [local turn record](../decisions/0045-how-each-turn-went-is-kept-on-the-machine-without-its-words.md)
  counts each model call the chat starts, including retries and calls interrupted
  by Stop. A token total stays unknown if any call omitted that count. A reported
  zero stays zero.
- For custom Chat Completions connections, either a finish reason for the first
  choice or a `[DONE]` event completes the stream. If the stream ends without
  either signal, the chat reports an error and leaves incomplete tool calls
  unexecuted.

## Not verified
- Live provider accounts and the native Windows desktop.

# Keep the conversation when a summary fails (shipped)

An empty summary could replace the conversation sent to the model. When a summary
request overflowed, a retry could leave out the middle and still replace the full history.

## Shipped
- Manual and automatic compaction report empty summaries and context overflow.
  The previous messages stay in the active conversation. Automatic compaction
  no longer retries with the middle missing.
- Before switching to a smaller context window, Coscribe checks the estimated
  size of the active messages against the available window. When they already
  fill it, Coscribe keeps the current model and suggests running `/compact`
  there first. Successful compaction still keeps older messages available.

## Not verified
- Exact token limits on live providers and the Windows desktop. The local tests
  used scripted models, including one without a published context limit.

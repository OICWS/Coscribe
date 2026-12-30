# Reject a cut explicitly configured Responses reply (partly shipped)

Why: Bug 425 in #2065 and the first safety correction for task 49-11b.
A stream could end without its final reply event and be accepted as complete.
In a controlled test, an incomplete file-tool request modified a temporary fixture.

## Shipped
- The Settings connection test reports an unfinished response as a failed connection or tool-result step instead of treating it as successful.
- Require the existing adapter finish signal for explicitly configured
  Responses connections. This does not change the provider request, routing,
  credentials, approvals or tool list.
- In the pinned scripted graph tests, three previously failing clean-EOF cases
  now fail before any tool runs and keep the original fixture bytes. All 12
  focused and compatibility controls passed. Complete text and tool replies
  still finish, and the complete tool control writes once.

## Not verified
- Windows native app and real models/gateway behavior were not tested here.
  Tests used a local synthetic HTTP transport and temporary fixture only.

## Follow-ups
- Task 49-11b remains open: terminal incomplete/refusal handling, other API
  formats, bounded recovery without re-running completed tools, and chat
  stream reset. The change is not an exactly-once effects guarantee.

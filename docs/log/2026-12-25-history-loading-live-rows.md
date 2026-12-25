# A conversation that is loading says so and keeps its running work (shipped)

Why: Bug 61 of #1609. Switching away from a conversation and back during a long task showed the
task's row with no word about the missing messages, and the row vanished when they arrived. #1920
had already stopped calling an open connection's wait a failure.

## Shipped
- A running task's row that arrives before the messages has a loading skeleton above it, and
  after five seconds the page says that the conversation is still loading.
- The row stays in place when the messages arrive, and gets its own result. A call that finished,
  or a reply being written, in that moment stays too, and nothing shows twice.
- "Retry conversation" shows when the connection was lost, or after a minute with no answer. A
  connection still being made counted as failed after five seconds.
- A connection that dropped and came back gets a full minute again.

## Left out
- Reading a long history newest first in parts, which the bug report also asks for. It needs a
  change of how the server stores and pages conversations.

## Not verified
- The Windows desktop app.

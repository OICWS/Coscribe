# PushNotification: a desktop notification from the model (shipped)

Why: #1306, step 7 of #1207. A scheduled run's end already notified the desktop app, but in a
long conversation turn the model had no way to tell a person who had looked away that the work
was done or was waiting for them.

## Shipped
- `conversation/push_notification.py`: `PushNotification(message)`, deferred, READ tier. The
  message is one line of at most 180 characters; at most one notification a minute per
  conversation; `sent: false` with the reason when a notification went out less than a minute
  ago or nothing is listening (no desktop app), so the model says it in the reply instead.
- The server passes `notify` into each session (`agent_notifier` in `web/background_events.py`,
  given in `web/app.py`): it publishes a `BackgroundEvent`
  of kind `agent` on the bus the desktop app's `/internal/events` stream reads, titled with the
  conversation's title, and `BackgroundEventBus.publish` returns how many subscribers it reached.
  Status `completed`, so Settings › Notifications' "Problems only" holds it back with finished
  runs. The desktop app shows it unchanged and a click opens the conversation.
- Built after the tools sub-agents take, so a sub-agent can't notify; the CLI passes no `notify`
  and has no such tool. The chat row reads "Sent a notification: <message>".
- Tests: `tests/test_push_notification.py` (the message, the minute apart, no listener, refusals)
  and `tests/web/test_internal.py` (a turn's call reaches a bus subscriber with the title).

## Not verified
- The native notification on Windows; the desktop app's path is the one scheduled runs already
  use, not changed here.

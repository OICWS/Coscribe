# Keep a scheduled wake pending while a chat waits for approval

A timer could start a new turn before the person answered a tool request. On
reconnect the chat then had no request to show. Waiting for the answer in the
poller could also delay reminders in other chats.

## Shipped

- The wake poller leaves the request pending when the chat is busy. The session
  checks the original interrupt and the current wake under its turn lock before
  starting a new turn. Other chats can still receive their wakes.
- Checking an interrupt leaves the browser and sidebar idle. Only an admitted
  turn announces its start and schedules end-of-turn work.
- A later poll can deliver the same wake after the person answers. Cancellation
  still removes it from the queue. A wake that starts its own approval counts
  as delivered and leaves that approval available on reconnect.

## Not verified

- The synthetic tests run on Linux with the local checkpoint store and a
  scripted model. Native Windows and live provider behavior remain unverified.

## Follow-ups

- Recheck the shared session code after the related work in #1341 lands.

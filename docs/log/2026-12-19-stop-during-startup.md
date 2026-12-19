# Stop ends a chat turn during startup (shipped)

A Stop while the server was preparing the prompt released the conversation lock
but left the page waiting for the reply until another Stop.

## Shipped

- A stopped prompt now sends one terminal reply before releasing the lock.
  It reports independent background work without reusing the previous reply.
- A repeated Stop during cancellation lets the first notification finish.

## Not verified

- Live providers and desktop interaction. The WebSocket regression uses a synthetic model.

## Follow-ups

- None.

# Open a conversation without blocking the thread list (#1451, part B)

The server used to construct the model, tools and graph on the event loop.
It now builds in a worker. Routes await a shared session under a per-thread
lock, also used to serialize deletion with construction. Hooks, connector
preparation and cache publication stay on the server loop. A worker-built
session keeps that loop for notifications from other threads.

The model membership check uses configured IDs without resolving credentials
for display. Actual provider setup still uses the configured credentials.

## Checked

With construction paused, the list returns the idle result. Two sockets
share the same build and the conversation receives a reply. The existing
saved-model and startup hook checks still exercise their own paths.

## Not verified

Live provider setup, Windows credential storage and desktop timings.

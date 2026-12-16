# The conversation list retries before it shows an error (partly shipped)

Why: "The conversation list couldn't be loaded." stayed under the header in the desktop app. The
list request sent at page load waits while the server builds the open conversation, can pass its
5 s timeout, and nothing asked again until the next turn ended (#1451).

## Shipped
- `frontend/src/lib/useThreadList.ts` holds the sidebar's list for `App.tsx`. A failed request is
  retried after 1, 2, 4 and 8 s. A failed refresh keeps the list already shown and raises no
  error; the bar shows only when no list has ever loaded and every retry failed. "Reload list"
  starts the retries over.

## Not verified
- The desktop app on Windows with real providers: that the bar no longer appears at startup.
  Screenshots are left to the planner (#1389); the bar's look did not change.

## Follow-ups
- Part B of #1451: the server builds a conversation on the event loop, which holds up the list
  request; also in `docs/plan.md`.

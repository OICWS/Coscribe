# Composer keeps drafts when sending fails (shipped)

Why: A send during startup could leave the person with no clear indication that their message had failed. See #1315.

## Shipped

- The composer waits for the connection to be ready before sending. On a failed attempt it keeps the draft and shows “Your message wasn't sent. Try again.”
- Vitest covers the failed attempt, a manual retry, and clearing the draft after a successful send.

## Not verified

- Windows desktop app.

## Follow-ups

- None.

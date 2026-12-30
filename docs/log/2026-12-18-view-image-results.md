# Show failed image views in the conversation (shipped)

A failed ViewImage call could say “Viewed” and count towards the images
viewed, even after the conversation was reopened.

## Shipped

- Failed calls say “Couldn’t view”. Group summaries separate them from
  successful calls before counting paths, including a retry of the same file.
- Chromium tests cover live events and replay, including keyboard access to
  the failed attempt's path and error.

## Not verified

- Windows desktop shell and live model calls.

## Follow-ups

- None for #1609 bug 24.

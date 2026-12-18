# Retry incomplete PowerPoint chart checks (shipped)

A stale category could hide a second, unchecked range from CheckDocument's
completion status, allowing the next call in the same turn to reuse the result.

## Shipped

- Chart checks retain both the confirmed mismatch and the incomplete check.
  CheckDocument lists the affected shape in `not_checked` so the next call retries.
- A completed check can still be reused even when it found a mismatch.

## Not verified

- Live model calls and desktop PowerPoint.

## Follow-ups

- None for #1609 bug 34.

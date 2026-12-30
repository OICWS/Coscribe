# A running command shows its time, and a wait for the model says so (shipped)

Why: a long command gave no sign of how long it had run, **Run in background** sat against the
card's edge, and between a finished tool and the model's next words the conversation showed nothing.
These are steps 3 and 4 of the general tool card (#1986, settled with the maintainer on 2026-12-25).

## Shipped
- A running script or code-module command shows its time after the title. It counts from when this
  page saw the call start, or from the approval; one read from the history shows no time.
- **Run in background** is at the right of its row with space under it.
- "Waiting for the model's reply…" with the time, in the detailed view, while a turn runs with no
  tool, no arriving words and nothing for the person to answer. It appears after two seconds, so a
  quick step doesn't make it flicker. After a minute it adds that the person can stop and try again.
  It never ends the request itself.

## Not verified
- The Windows desktop app and a real model.

## Follow-ups
- A background task's state on its own line, after #1926.

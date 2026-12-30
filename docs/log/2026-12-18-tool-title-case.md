# Keep tool identifiers intact in collapsed chat titles (shipped)

Sentence casing changed the spelling of tool identifiers after commas.

## Shipped

- The chat header preserves a bare label that matches a tool called in the group, including the running suffix. English phrases such as `read a file` still follow sentence casing.
- The collapsed component regression covers both orders of the three calls in #1609 bug 19, a live last call and a normal action phrase.

## Not verified

- The Windows desktop shell and live model calls. Chromium replayed synthetic tool history.

## Follow-ups

- None for bug 19.

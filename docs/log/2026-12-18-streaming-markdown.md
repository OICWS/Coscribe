# Streaming keeps earlier replies rendered (shipped)

Why: Each update to a live reply sent every earlier reply through the Markdown parser again.

## Shipped
- The transcript keeps the same file lookup while names and paths match. Markdown reuses the rendered reply until its text or the file lookup changes.
- In the ChatLog test, 64 live updates caused 320 extra parses with 5 earlier replies and 3,200 with 50. Both now cause zero extra parses after warm-up.

## Not verified
- The test counts parser calls. Typing latency and Stop response time on Windows remain unmeasured.

## Follow-ups
- None.

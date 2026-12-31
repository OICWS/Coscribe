# Keep chat context when a summary contains only zero-width formatting (Bug 421, partial)

Why: a summary consisting of whitespace and zero-width separators or
joiners gives the model no text to continue from.

## Shipped
- Manual and automatic compaction use the existing empty-summary failure
  path for whitespace mixed with U+200B, U+200C, U+200D, U+2060 or U+FEFF.
  These characters are preserved inside summaries containing visible text.

## Verification
- Scripted WebSocket tests check the error, retained context and subsequent
  conversation. A visible summary with a joined emoji remains intact.

## Not verified
- Live providers and native desktop sessions. This change does not judge
  refusals, summary quality, truncation or every possible invisible character.

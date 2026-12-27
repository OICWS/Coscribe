# Highlight the original text after a case-insensitive chat search (shipped)

Why: In a message such as “İstanbul office: budget report”, Find highlighted “udget ” instead of “budget”. Searching for the final word could leave the previous result highlighted.

## Shipped
- Keep the existing literal, case-insensitive comparison while mapping highlight offsets to the original message. A match within a lowercase expansion highlights the original character.
- Cover multiple matches, stepping through matches, the last word, clearing Find, ASCII, emoji and literal punctuation.

## Not verified
- Native Windows desktop; the interactive checks use Chromium and synthetic conversation history.

## Follow-ups
- None.

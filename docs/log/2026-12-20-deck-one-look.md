# A new deck is checked once, then delivered (shipped)

Why: building one deck took 10 to 20 minutes and millions of tokens. Measured on eval tasks 01
(6 slides) and 13 (17 slides): 45 to 61% of the time and 77 to 91% of the input came after the
first successful build, in rounds of looking at slides one per reply, editing, rebuilding and
`ReviewWork`, although every review there found warnings only (#1341, comment 7887494669).

## Shipped
- The system prompt sends a deck that `BuildPresentation` built to its build's own check, not to
  `ReviewWork`; a review's warnings are no reason to rebuild.
- `ReviewWork`: a report with no error says to deliver; a second review of a file whose last
  review this turn had no error is refused.
- `PreviewSlides` adds `contact_sheets`, the slides nine to a numbered sheet, offered as the
  previews to open; the PPTX Pages and Slides skills open them in one reply.
- Once a deck built from pages was previewed in a request, its next build and preview say to
  deliver it.
- Tasks 01 and 13 on `opencode:deepseek-v4.1-flash`, one run each, before and after: 1794 to
  951 s (-47%), 15.5M to 4.6M input tokens (-70%), 163 to 118 tool calls; facts checks all pass;
  blind judge (DeepSeek, 3 rounds, both decks per request) design 4.22 to 4.42, content 4.23 to
  4.45, coherence 4.47 to 4.55. With only the prompt and `ReviewWork` changes, task 13 ran into
  the 30-minute limit: the model kept its own look-edit-rebuild loop going.

## Not verified
- One run per task per side: single runs of a task swing widely, so the numbers are a direction.
- Other conversation models than DeepSeek Flash, and the desktop app on Windows.

## Follow-ups
- Phase timing (draft vs after first build) and a copy of the first build in eval results.

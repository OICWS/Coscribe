# The slide card keeps its preview while selecting objects (shipped)

Why: entering the editor on a click replaced the slide preview with a second
drawing. Text could shift and SVG decorations could change even before a save.

## Shipped

- Selection uses the existing preview. The editor draws its own layers for
  typing, dragging or a local change. Turning to another slide clears editing
  and shows that slide's preview.
- Embedded SVG drawings carry their inherited fill and stroke when the first
  save converts a slide to a section.
- The handoff to the agent and its slide guide point to the current source
  files in mixed SVG and HTML decks and the same PPTX output.

## Not verified

- The reporter's original deck and playback in the Windows desktop app.

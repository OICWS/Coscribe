# The slide editor keeps drafts of real edits only, and selects only what is clicked (shipped)

Why: the maintainer saw an object become selected while AI rebuilt a deck, and "Unsaved draft · Slide 2"
for a slide nobody had changed (#1382, reports of 2026-12-25).

## Shipped
- A double-click and Escape in a text or a table saves nothing and keeps no draft, also where the slide
  spells the text in another way than typing writes it back (`<strong>`, a line break at the end). Before,
  that alone rewrote the .pptx.
- Typing that is taken back before it ends clears the draft it had made. A change whose save failed keeps
  its draft, with the version it was made on.
- The click that starts editing selects what it hit once, on the deck it was made on. A rebuild or a pause
  no longer repeats it on the new slide.
- The draft notice names the slide in its title, says why an outdated draft can't be applied, and its button
  says it downloads the draft's content as a .txt. It is translated to Chinese.

## Not verified
- The desktop app on Windows, and a rebuild by a real model.

## Follow-ups
- Deleting an object still swaps the whole slide's picture: the second pull request for #1382.

# Keep the other objects in place after a deletion (shipped)

Removing a label or shape could convert an SVG page to HTML. The conversion
could split the other named groups on the slide (#2083).

## Shipped

- Check that the panel removed exactly the requested object. Accept the
  whitespace that remains after a browser removes an element.
- Keep a list of unused numeric shape IDs in the SVG. This keeps the remaining
  shapes' IDs stable across a save and a rebuild.
- Compare the candidate slide to a copy with just that shape removed.
  Leave the other slides, pictures and history checks in place.

## Not verified

- Office on Windows with an interactive group move after deleting a member.

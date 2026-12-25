# The exported slide follows its page

Part of #1341 (batch 47, V6, export half). Ten defects where the page and the .pptx disagreed.

- **Shapes from an SVG page.** A ring segment drawn as one dash is where the page draws it, at any
  thickness, under any transform, with any offset and with its round or square ends (272). It is
  painted with its part of the circle's linear gradient; a radial one is refused. A linear gradient starts and ends
  where the page says and is solid beyond (233). A polygon is a PowerPoint preset only when its
  corners go around the outline in order, so a crossed one and a triangle closed by repeating its
  first corner keep their shape (217). An open `<polyline>` or `<path>` keeps its fill (228).
- **Sections.** A `<br/>` inside bold, italic or a span is a line break in a table cell, and a new
  line in the source is a space, as in HTML (151), and the file has a real line break where
  it had a line feed inside the text, also in a chart's title. Text outside every element that could show it
  is an error that names the text; before, the build dropped it and reported success (193).
- **Pictures.** The alternative text of a section's picture, and an `aria-label` or `<title>` on a
  page's picture, is in the deck, and survives turning a page into a section (366).
- **What the build reads in a page.** Only an `<image>` or `<img>` that places another page makes
  it a picture. The same words in notes, text or a comment no longer drop a slide (204). The
  design system check looks at attributes and chart colours, not at words such as "#478912" (200).
  The size compared with a redrawn picture is the one the deck gets: `style` over attribute,
  inherited, on a tspan, and scaled by a group (249).

A deck built before this and rebuilt after it can change in these places. A straight two-point
line stays PowerPoint's own line.

Rendered in LibreOffice beside the source pages: 34 shapes look the same, except two
that LibreOffice itself draws another way: a gradient at an angle in a box that is not square, and
the middle of a self-crossing outline.
Not verified: PowerPoint on Windows.

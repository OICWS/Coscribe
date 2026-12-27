# Keep the last readable draft slide on screen during a rewrite (shipped)

A partially written page could replace a readable slide with a broken image
while Coscribe was building a presentation.

## Shipped

- The Slides panel keeps the last complete thumbnail visible until the new
  image decodes. A late result from an older revision cannot replace it.
  Changing the deck, conversation or page starts a fresh preview.
- In Chromium, the middle page of a three-slide draft stayed visible through
  a failed rewrite and updated on the next valid image. The other thumbnails
  and page labels stayed in place in English and Simplified Chinese, in light
  and dark themes.

## Not verified

- Native Windows rendering and a full PowerPoint handoff. The browser check
  used the draft preview component with synthetic SVG responses.

# Save a generated SVG beside a picture-free section (shipped)

Why: inserting or converting one slide could make the next ordinary panel
edit turn a different page into HTML as well (#2083).

## Shipped

- The local writer still targets only SVG. It checks every source name and
  digest, including unchanged HTML sections, in the original page order.
- A section with a picture or a recorded picture input still takes the full
  build path. Recovery of a missing PNG stays limited to simple SVG decks.
- Both formats stay in the manifest, staged revision and undo snapshot.
  Tests cover either page order, altered input, stale saves and exact undo.

## Not verified

- Office: opening the edited mixed deck in Windows PowerPoint.

## Follow-ups

- #2083 separately tracks writing new slides directly as SVG.

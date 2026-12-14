# Check linked pictures on a generated Slides edit or undo (shipped)

Why: A replacement PNG of the same size and name could enter a presentation
when someone edited only the title of another slide. Undo could also restore
the words of an earlier version with the wrong picture.

## Shipped

- #1406 fingerprints the local reference and the bytes consumed by the
  DrawingML converter before image optimization. This uses the existing
  scoped loader. It never follows a path from a history record.
- Claim a free filename when creating a pasted picture. If two uploads
  choose the same name, the second gets a numbered file and the first
  keeps its own bytes.
- Each build and undo state keeps these fingerprints. A card edit may add
  and remove references. A retained input must match. Undo and redo compare
  the complete target set, including pictures removed since that version.
- On a mismatch the card keeps the existing files. Restore the original
  bytes to retry, or verify the new pictures and request an explicit rebuild.
  A legacy deck with unverifiable linked pictures needs that rebuild. Plain
  text and embedded data still work. An intact text-only deck can accept its
  first paste without a prior receipt.

## Not verified

- Interactive PowerPoint on Windows and interference from another application
  during final replacement. A preview can still reflect a newer local picture.

## Follow-ups

- #1359 tracks retaining missing originals, uploads before the first save
  and recovery after interruption. Digests alone cannot recover lost bytes.

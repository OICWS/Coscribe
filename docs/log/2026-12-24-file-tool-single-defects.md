# Six single defects of the file tools and the web search (shipped)

Why: Six reported defects had no cause in common, so they were fixed together, each with its own
test. Bugs 214, 221, 244, 250 and 269 of #1609, and 383 of #1898.

## Shipped
- A sound or video can be added to a deck that already has a sound. The first try failed with
  "Part has no attribute sha1".
- A dashboard export that fails while writing leaves no half file, so the next try works.
- A dashboard page keeps its chart library when a comment before it shows the same tag. The export
  succeeded and the page stayed empty.
- The length of a fragmented video, as phones and screen recorders write, counts all of it. The
  next video of a chain started too early.
- An empty cell that keeps its link reads as empty, and stays empty when an edit writes the
  workbook anew. That edit wrote the link's address into the cell.
- A web search whose engines all refused the request says so with the HTTP status, does not ask
  them again at once, and leaves each alone for as long as it asked. A page without results is no
  longer told as "no match": a check for automated traffic looks the same.

## Not verified
- Playing the videos in PowerPoint, and the search engines' own refusals: both use made-up answers.

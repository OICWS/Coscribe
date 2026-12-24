# Keep newly saved slide comments visible after a slow read (shipped)

Why: a comment appeared after it was saved, then vanished when an earlier, empty read
arrived. The comment was still stored; only the panel had gone back to the older snapshot.

## Shipped
- Only the most recently started comment read can replace the visible comments or report
  a read error. Saving and polling use the same requests as before.

## Not verified
- Native Windows desktop was not tested.

## Follow-ups
- None.

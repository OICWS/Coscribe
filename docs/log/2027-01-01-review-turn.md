# Keep the current request visible during review (Bug 435)

Why: a completed ReviewWork call could replace the whole turn with a folder
access notice when the reviewer could not use a workspace image as a preview.

## Shipped
- Check an ordinary image path against the original workspace in the model's
  current turn. Generated preview names still use the preview check.
- When only a declined Write target is unavailable, keep the checked request
  text and the decline notice without replaying the draft. A withdrawn read
  still hides the turn. Stored history and approval checks are unchanged.

## Not verified
- Windows and real model sessions. The regression tests use synthetic messages.

## Follow-ups
- None.

# Insert a picture on the slide that requested it (shipped)

## Shipped

- Paste, drop, the picker and AddSlideImage validate the decoded image and record its digest,
  format and intrinsic size. Source decks keep an exclusive asset and use the panel save path.
  Imported decks embed the validated bytes and remain native.
- The panel waits for preceding text edits. It sends the original slide and revision, reports a
  cancelled upload when leaving the slide and refuses late results after a conflicting save.
- Deletion leaves the asset available to undo. Browser tests compare the three upload records.
  See the [light](screenshots/2026-12-15-slide-picture-light.png) and
  [dark](screenshots/2026-12-15-slide-picture-dark.png) cancellation notices.

## Not verified

Desktop PowerPoint and operating system clipboard integration outside Chromium.

## Follow-ups

Unreferenced uploads and external replacements remain under #1359.

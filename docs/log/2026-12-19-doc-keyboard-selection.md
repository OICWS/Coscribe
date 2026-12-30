# Preserve a Word keyboard selection after focus (shipped)

The browser could move the caret before ProseMirror observed the new selection.
A pending focus callback then wrote the old editor position back into the page.

## Shipped

- Updated the locked ProseMirror view to 1.44.4 and its required transform to 1.13.0. The focus callback checks whether the browser selection has moved before syncing.
- Added a Chromium regression that runs the callback between ArrowLeft and selectionchange, selects the time with Shift+ArrowLeft, replaces it and reopens the saved document.

## Not verified

Native Word and Windows keyboard behavior.

## Follow-ups

None for bug 38 in #1609.

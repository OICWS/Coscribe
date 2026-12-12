# Editing imported presentations on the card (#1366)

Keep the Office preview visible while editing. Scale the hit areas to the same
centred rectangle as the image. The object menu also reaches placeholders whose
bounds come from a layout. The server lists permitted operations for each shape.
Without that list the card continues to show the read-only notice.

The file picker, drop and clipboard submit a picture against the current package
digest and slide ID. A rejected change leaves the text field available to copy.
Refresh explicitly to load the latest file after a conflict. Undo and redo use
the imported package history, separate from page edits.

## Verification

The Slides browser tests cover read-only fallback and a rejected stale edit.
Set COSCRIBE_E2E_NATIVE=1 with a working Office converter to check the real file
after double-clicking a shape, changing text and fill, inserting a picture,
deleting a shape and stepping back and forward. The local run used Chromium,
LibreOffice and a stub model. Windows PowerPoint remains unverified.

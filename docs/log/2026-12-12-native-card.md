# Editing imported presentations on the card (#1366)

Keep the Office preview visible while editing. Scale the hit areas to the same
centred rectangle as the image. The object menu also reaches placeholders whose
bounds come from a layout. The server lists permitted operations for each shape.
Without that list the card continues to show the read-only notice.

The file picker, drop and clipboard submit a picture against the current package
digest and slide ID. A rejected change leaves the text field available to copy.
Refresh explicitly to load the latest file after a conflict. Undo and redo use
the imported package history, separate from page edits.

The native API can save a single line. If one text run already contains a
line break, the card shows the full text for copying and leaves editing it to
PowerPoint. Pasting multiple lines into a single-line object keeps the draft
and asks for the breaks to be removed. An unapplied draft also keeps the
current slide open on thumbnail, keyboard and Canvas navigation, including
after a rejected save. Apply the text or close the form to leave. After a
discard, the card waits for the next read before accepting a new edit. That
read can return the same file version.

## Verification

The Slides browser tests cover read-only fallback, line breaks, navigation,
a rejected stale edit and a delayed refresh. In a separate run, changing the
second slide on disk caused a real conflict. The card kept the first draft
until it was discarded and refused another edit until the new file arrived.
Set COSCRIBE_E2E_NATIVE=1 with a working Office converter to check the real file
after double-clicking a shape, changing text and fill, inserting a picture,
deleting a shape and stepping back and forward. Each reopen checks an
untouched title with a literal line break. The local run used Chromium,
LibreOffice and a stub model. Windows PowerPoint remains unverified.

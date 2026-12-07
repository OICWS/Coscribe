# A Doc conflict lists only the person's own changes (shipped)

Why: after a save was refused because another conversation changed the Doc, the conflict draft was
the whole page as it stood in the editor, so finding one's own edits in it meant reading the old
revision line by line.

## Shipped

- The draft is now the person's unsaved changes against the revision they edited, one entry per
  block: changed (with the old text struck through), added or removed, each with Copy. It is still
  kept for the conversation in this app window while the latest version is loaded.

## Not verified

- The native Windows desktop app.

# Keep imported slide history on an unchanged edit (shipped)

Why: Applying the current fill again consumed an undo step and discarded an available redo.

## Shipped
- A verified native edit with no changed package members leaves the imported PPTX and the conversation's undo and redo stacks untouched. A real edit still starts a new branch.

## Not verified
- Windows PowerPoint and the desktop UI were not exercised.

## Follow-ups
- None.

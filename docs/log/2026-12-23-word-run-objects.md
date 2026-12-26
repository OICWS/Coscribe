# Keep an invoice stamp beside edited text

Why: Editing an amount in Word could remove an inline drawing sharing its run, even
though the image file still existed inside the document.

## Shipped
- Word's text replacement and deletion leave the bordering drawing, tabs and breaks
  outside the revision. Accepting or rejecting the edited text keeps the drawing.
- If the selected text crosses the object, or the mixed run cannot be safely split,
  the edit refuses instead of dropping content.

## Not verified
- Native Word on Windows.

## Follow-ups
- Inserting new text is a separate path; this change does not cover it.

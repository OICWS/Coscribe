# Word edits distinguish dashed identifiers from undashed identifiers (shipped)

Why: Word can store a nonbreaking hyphen as a run element instead of text. Ignoring
that element made an edit for an undashed order number match a different number.

## Shipped
- Plain `Edit` and `MultiEdit` include the native hyphen in matching and removal.
  Existing dash normalization still applies. Editing digits beside the hyphen
  leaves the original native punctuation and run formatting intact.

## Not verified
- Opening the saved example in Windows Word.

## Follow-ups
- None in the plain paragraph editor.

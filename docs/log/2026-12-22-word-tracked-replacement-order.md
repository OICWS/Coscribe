# Keep tracked Word replacements at the matched text (shipped)

Why: A later pending deletion in the same paragraph could pull new words away from
their intended position.

## Shipped
- `ReplaceDocumentText` places the insertion next to the deletion it just created.
  Unrelated revisions keep their order and can be reviewed separately.

## Not verified
- Opening the result and accepting or rejecting edits in Windows Word.

## Follow-ups
- None.

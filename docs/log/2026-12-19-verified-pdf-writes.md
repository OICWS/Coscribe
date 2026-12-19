# Verify PDF writes before replacing files (shipped)

Why: A PDF footer can be correct even if the edit removed a cover or another app saved a new version during rendering.

## Shipped

- Bind source, insertion inputs and destination to the commit, including save-as. Compare the staged file against the planned page order, navigation and requested paint or metadata changes.
- Return the checked changes on edits and the prior page count on whole-file replacements. Verify the staged replacement against the exact rendered bytes.

## Not verified

- When rewritten pages lack distinct, stable body text, the receipt lists page order as unverified and the edit result warns the caller to check it. A saved file alone does not establish page order.
- Visual rendering in desktop PDF readers and signed documents.

## Follow-ups

- None for the PDF writers in this batch.

# Show refused actions in the Artifacts menu (shipped)

Why: A closed options menu could remove its own failure dialog before a person ever saw the reason.

## Shipped
- A failed Duplicate or confirmed Delete keeps the existing localized dialog open until dismissed. File artifacts and design systems use the same request guard; changing cards does not attach the previous card's error to the next one.
- Delete still requires confirmation. No changes to server behavior, permissions or file handling.

## Not verified
- Native Windows and real operating-system deletion. Browser tests intercept file and design-system responses and change only fixture data.

## Follow-ups
- None.

# Composer padding focuses the message box (shipped)

Why: Clicking inside the message box border could leave the text area unfocused, so typing there had no effect. See #1316.

## Shipped

- Clicking the composer padding places the caret at the end of the draft.
- Two Vitest cases cover focus and caret placement from the padding and normal Send button behavior.

## Not verified

- Windows desktop app.

## Follow-ups

- None.

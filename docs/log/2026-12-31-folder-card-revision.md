# A folder's settings are accepted as their card shows them (shipped)

Why: accepting a folder's `.coscribe/` is the person's answer to the card in Task details, so it holds
for the content on that card (decision 0108).

## Shipped
- `WorkspaceFolders.shown` gives the card a `revision` of the folder's content and of the accepted rules
  that hold meanwhile. `POST /api/threads/{id}/workspace-notes` requires it.
- When the folder or those rules differ from the card, the server answers 409 with the current card and
  stores nothing. The card then shows that content, says that nothing was accepted, and asks again.
- This covers everything the card accepts: notes, skills, rules, variables and connectors, for **Use
  them** and for **Confirm**.
- Notes, settings and connectors count by their content at any size.

## Not verified
- none

## Follow-ups
- none

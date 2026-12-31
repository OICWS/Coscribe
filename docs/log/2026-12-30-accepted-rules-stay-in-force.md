# Accepted deny and ask rules hold while a folder waits (shipped)

Why: a person accepts what a folder keeps in `.coscribe/` as a whole. Their `deny` and `ask` rules
only hold things back, so they don't wait with the rest (decision 0107).

## Shipped
- Accepting a folder also records its `settings.json` on its own (`conversation/workspace_folder.py`).
  While something else in the folder waits for the person and that file is as they accepted it, its
  `deny` and `ask` rules hold in every mode, in conversations and in workflow steps.
- New and changed skills, notes and connectors, `allow` rules and variables wait for "Use them" as
  before. So does a changed `settings.json`, whole.
- Folders accepted earlier are covered without asking again.
- The card with "Use them" and the website say so.

## Not verified
- Windows: the packaged app. The change has no Windows branch.

## Follow-ups
- none

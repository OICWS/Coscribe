# Accepted deny and ask rules hold until the person accepts new ones (shipped)

Why: a workspace's rules are the person's. A change of `.coscribe/settings.json` made outside Coscribe,
or its removal, waits for them, and the rules they accepted hold meanwhile (decision 0108).

## Shipped
- Accepting a folder keeps its `deny` and `ask` lists in the state folder
  (`conversation/workspace_folder.py`). They hold in every mode, in conversations and workflow steps,
  until the person accepts the folder again.
- The card in Task details says when the rules changed or were removed and asks to confirm again (English and Chinese).
- `allow` rules, variables, connectors, notes and skills wait as before.

## Not verified
- Windows: the packaged app. The change has no Windows branch.

## Follow-ups
- none

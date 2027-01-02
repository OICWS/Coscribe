# 0107: Accepted deny and ask rules hold while something else in the folder waits

Status: proposed (2026-12-30; Collins decided that rules the person accepted stay in force while the
settings file is as they accepted it, and that new skills still wait for them). Extends 0044 and 0048. The need for
an unchanged settings file is changed by 0108. What folders accepted earlier do is changed by 0109.

## Context
The person accepts what a folder keeps in `.coscribe/` as a whole (0044), its `settings.json`
included (0048). That suits what a folder brings: skills, notes, connectors, permissions. A `deny` or
`ask` rule only holds things back, so it doesn't have to wait for an answer about something else.

## Decision
- **Accepting also records the `settings.json` on its own**, beside the fingerprint of the whole, in
  `workspace-trust.json` in the state folder.
- **While the folder waits for the person and that file is as they accepted it, its `deny` and `ask`
  rules hold**, in every mode, in a conversation and in a workflow's step.
- **Everything else waits as before**: `allow` rules, `env`, connectors, notes and skills, new or
  changed. They can widen what runs or tell the model what to do.
- **A `settings.json` that differs from the accepted one waits whole**, as before.
- **The folder stays in its place.** The file tools write skills in `.coscribe/`, but never move or
  rename the folder itself, as they never write its notes, settings or connectors (0044, 0048).
  Nor do they move or rename the workspace folder that holds it.
- Folders accepted before this get the record the next time they are seen as accepted. Nobody is asked
  again.

## Consequences
- `WorkspaceFolders.accepted_settings` can return the limits alone. A reader that needs the whole
  file accepted gets none of the rest, so it needs no check of its own.
- The panel still shows the folder as waiting, with "Use them".

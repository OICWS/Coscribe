# An earlier handoff no longer hides later results (Bug 52)

Why: one file handed over in any turn switched off the rule that shows finished files, so decks
made in a later turn were missing from Task details, and Outputs was empty if the old file was gone.

## Shipped
- A handoff picks the results of its own turn only. Files written in a turn without one are shown
  by their format, as before the first handoff.
- A file written again no longer counts as handed over by the earlier turn.
- A file that no loaded message wrote stays hidden once something was handed over, as before.

## Not verified
- A browser session on Windows.

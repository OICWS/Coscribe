# Undo my slide edits in English and Chinese (shipped)

The presentation menu needs to distinguish undoing the person's changes
from reversing Coscribe's changes (#2083, #2078). The confirmation dialog
used to switch to English in a Chinese session.

## Shipped

- The menu, dialog, confirmation and save notice now describe the person's
  edits in the selected language. The dialog identifies the last Coscribe
  save and explains how to bring the edits back.
- The file menu and confirmation share a history icon. The web viewer
  leaves room for the navigation toggle in the upper left. The dialog
  uses the shared ConfirmDialog with optional details. It focuses Cancel,
  supports Escape and separates Redo from the main action. Existing
  confirmations keep their previous appearance and actions.
- Two browser tests move a card, cancel the dialog, undo the edits and redo.
  They check the saved source at each step. Before and after screenshots
  in both languages and colour schemes are under docs/log/screenshots.

## Not verified

- Windows desktop shell and native PowerPoint.

## Follow-ups

- #2083 covers long histories in a separate change. #2078 covers undoing
  changes made by Coscribe.

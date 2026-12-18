# File cards wait for the finished turn (shipped)

A copied deck looked ready before its edits, and a trial PDF and page renders appeared above the
message box while verification was running ([reports](https://github.com/OICWS/Coscribe/issues/1539#issuecomment-7813586165)).

## Shipped
- Chat shows completed files when a turn ends, even after Stop or an error. Reopened
  conversations recover notices when the completed answer is already in history.
- A deck in an active build has one live preview marked “In progress”. A turn that
  hands over files leaves its other script outputs in the steps.
- RunPython and RunNode set the standard temporary directory variables to the disposable run
  folder even without isolation. Tests exercise the copy, edit, check and handoff in React and
  real scripts with the inherited temporary directory pointing into the workspace.

## Not verified
- Windows and a live model. The Windows container can still override Node's temporary directory.

## Follow-ups
- Explicit workspace scratch paths remain in [the plan](../plan.md). Their names alone cannot
  distinguish temporary files from a person's own work.

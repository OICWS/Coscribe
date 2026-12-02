# Find the files a scheduled run used (shipped)

Why: A scheduled workflow can change after a run. The run needs to keep the files that execution actually used.

## Shipped

- Scheduled opens on the active workspace, with All workspaces available.
- The Files panel for a run opens on This run. New workflow runs retain file inputs and observed file activity on individual step records, including completed writes before a failure.
- Editing a workflow leaves prior run records intact. Historical files open within current access and missing or inaccessible files are shown as unavailable.

## Not verified

- Windows Electron.

## Follow-ups

- #1188 tracks atomic output naming, concurrent Office edits and independent copies.

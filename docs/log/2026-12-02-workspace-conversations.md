# Find a workspace’s sessions and a conversation’s files (shipped)

Why: Sessions in a shared workspace can leave several reports, attachments and reference files in the same folder. People need to find their conversation and the files it touched.

## Shipped

- Sessions opens in the active workspace, with All workspaces available alongside the Active and Archived tabs.
- Files adds This conversation beside Whole workspace. The view uses retained conversation history to show attachments and files created, edited or read. New forks mark inherited activity. Both views open the original files in the same previews.
- Missing files drop out when the view reloads. Activity points to files in the folders the conversation can already read.

## Not verified

- The Windows Electron build.

## Follow-ups

- See #1188 for concurrent output naming, stale Office edits and the selected-file independent copy.

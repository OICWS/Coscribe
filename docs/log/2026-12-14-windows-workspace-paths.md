# Windows workspace checks reject ambiguous names (shipped)

Why: A generated example on #1390 exposed a difference between the path the folder check
accepted and the result of resolving the same name again on Windows (#1396).

## Shipped

- `WorkspaceScope` checks Windows path components before lookup and after resolution.
  It refuses names made entirely of spaces and dots, except the usual `.` and `..`.
  The same rule covers the workspace, selected folders and protected paths.
- Regression tests pin the reported input for read, write and delete. The containment
  property, its generated inputs and the permissions in [0053](../decisions/0053-a-workspace-uses-only-the-allowed-folders-it-picks.md)
  stay in place.

## Not verified

- Network shares and every Windows filesystem configuration.

## Follow-ups

- Verify dependency PR #1390 against the fix on main before the planner merges it.

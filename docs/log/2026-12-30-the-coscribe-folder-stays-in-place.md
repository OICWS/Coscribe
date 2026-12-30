# The file tools leave a workspace's `.coscribe` folder where it is (shipped)

Why: the folder keeps what the person set for work there. The file tools already never write its
notes, settings or connectors; the folder itself is the person's to move or rename too (decision 0107).

## Shipped
- `WorkspaceScope.resolve` refuses to move or rename `.coscribe`, however the path is written, and
  says that only the user does that. Skills in it can still be written and moved.
- It also refuses to move or rename the workspace folder, or a folder that holds it.
- The website says so.

## Not verified
- Windows: the packaged app. The tests run in the Windows CI job where it selects them.

## Follow-ups
- none

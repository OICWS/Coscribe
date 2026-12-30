# Office previews tell the agent how to open them (shipped)

A Word thumbnail has a managed name. Trying to open it as a workspace file
made a successful write look like a missing file.

## Shipped
- Office tool results identify each preview by type, handle and the tool that
  displays it, `ViewImage`. The existing thumbnail and slide list fields remain
  available to chat cards and `ReviewWork`.
- `Read` points the agent to `ViewImage` for a handle returned by its file tools.
  Workspace files take precedence. The hint does not read any image.

## Not verified
- Desktop Office rendering on Windows and a live model's choice of tool.

## Follow-ups
- None.

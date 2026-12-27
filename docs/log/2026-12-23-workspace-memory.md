# Manage project notes from the Memory panel

## Shipped
- View, edit, approve and remove Markdown notes. Set the project goal and opt into capturing
  explicit preferences. The primary folder is shared by all conversations using that folder.
- Use reviewed versions on relevant requests and open the referenced file from Context.
  If it changed outside Coscribe, review the new contents first.
- Draft a request without sending it, or explicitly archive labelled completed work and logs.
  The original index stays in place until the archive has been verified. See decision 0099.
- The Memory dock names the active workspace and its folder, independent of the workspace picker.
  Context references open the corresponding file there after any pending edit is resolved. A pending
  reference is named and may be cancelled or opened after saving or confirming discard. It stays
  in the main window and preserves pending edits across workspace visits. Escape goes back a step; closing with unsaved changes
  asks for confirmation in a modal dialog.
- When another window changed the workspace, an unsaved goal is shown beside the goal saved now. It
  replaces that goal only after the person keeps their text and saves again.

## Author validation of the revised layout
- Real production Chromium, isolated synthetic workspaces, English and Simplified Chinese in light
  and dark. The chooser retains only workspace selection, creation and settings. The Memory dock
  names the active workspace and its folder.
- The actual Context entry opens the right source, makes pending references visible, preserves goals
  and note drafts through cancellation, refusal and workspace switches, and shows the latest
  revision with a stale-reference warning. Reference opening is unavailable until the workspace is
  ready. A cancelled or handled link cannot revive on a remount.
- The actual local service returned HTTP 403 on writes; the drafts and prior stored values were
  retained. The real save/reopen CI regression requires success with supported filesystem locks.
  A separate browser fixture proves the UI waits for the original note save before reading the
  queued source.

New layout screenshots (synthetic data; historical screenshots remain for provenance):
- [workspace-memory-dock-en-light.png](screenshots/workspace-memory-dock-en-light.png)
- [workspace-memory-dock-en-dark.png](screenshots/workspace-memory-dock-en-dark.png)
- [workspace-memory-dock-zh-CN-light.png](screenshots/workspace-memory-dock-zh-CN-light.png)
- [workspace-memory-dock-zh-CN-dark.png](screenshots/workspace-memory-dock-zh-CN-dark.png)
- [workspace-memory-chooser-en.png](screenshots/workspace-memory-chooser-en.png)
- [workspace-memory-reference-pending-en.png](screenshots/workspace-memory-reference-pending-en.png)

## Not verified
- A synchronized folder on Windows, real model responses and translated text at every zoom.

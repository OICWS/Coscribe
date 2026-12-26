# Manage individual approval rules in workspace settings

## Shipped
- Open Rules from the active workspace’s settings, independently of the Memory panel. Other
  workspaces direct the user to switch a conversation before reviewing their rules; the existing
  thread-scoped permission service is unchanged. Choose a file action, its
  scope and when to ask. Review the exact condition before saving. A description alone
  never grants access. The editor supports Write, Edit and MultiEdit. Unrecognized or
  unsupported conditions remain in the settings file.
- Keep permissions in the workspace's existing settings. Changes recheck the reviewed
  folder contents, including skills and connectors. An old revision or an unrelated
  change does not gain approval. A file grant must also cover the resolved path.
- An approval uses the updated rule on its next decision. Denials take priority, followed
  by requests to ask. External actions keep their existing protections.
- The rule editor is a modal dialog over the workspace dialog. A choice list opened in a modal
  dialog hangs off that dialog, where it can be reached.

## Author validation of the revised layout
- Real production Chromium, isolated synthetic workspaces, English and Simplified Chinese in light
  and dark. The existing chooser gear and Settings → Workspaces open the active workspace's Rules.
  Another workspace shows switch-first guidance and issues no rules request.
- The existing permission action, scope and description editor remains reachable, with the exact
  rule preview. A local HTTP 403 refusal left the edited draft and existing rule intact; a separate
  real save/reopen CI regression requires successful writes with supported filesystem locks.

New layout screenshots (synthetic data; historical screenshots remain for provenance):
- [workspace-rules-list-en-light.png](screenshots/workspace-rules-list-en-light.png)
- [workspace-rules-list-en-dark.png](screenshots/workspace-rules-list-en-dark.png)
- [workspace-rules-list-zh-CN-light.png](screenshots/workspace-rules-list-zh-CN-light.png)
- [workspace-rules-list-zh-CN-dark.png](screenshots/workspace-rules-list-zh-CN-dark.png)
- [workspace-rules-settings-en-light.png](screenshots/workspace-rules-settings-en-light.png)
- [workspace-rules-wrong-workspace-en.png](screenshots/workspace-rules-wrong-workspace-en.png)
- [workspace-rules-editor-en-light.png](screenshots/workspace-rules-editor-en-light.png)
- [workspace-rules-editor-zh-CN-dark.png](screenshots/workspace-rules-editor-zh-CN-dark.png)

## Not verified
- Windows filesystem aliases and live provider responses.

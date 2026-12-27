# The first chat saves in the chosen workspace (shipped)

The first chat should use the folder the person chose for both saved files and
attachments, as specified in [decision 0048](../decisions/0048-a-workspace-is-a-folder-the-person-picks.md).

## Shipped
- The server checks the first workspace choice before making a new Default chat
  available. If its folders changed, the server builds its tools for the current
  folders. Existing files, folder grants and scheduled runs are unchanged.
- Only the registered session receives inbox and background task notifications.
- Synthetic tests check the first reported folder, an approved write, an upload
  after reconnecting and delivery of a message from another chat.

## Not verified
- Native Windows desktop behavior.

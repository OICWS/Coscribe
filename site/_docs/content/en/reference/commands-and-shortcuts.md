---
title: Commands and keyboard shortcuts
description: Find the keys to start a new line, copy a conversation, stop a reply or switch workspaces.
---

Press <kbd>Shift</kbd> + <kbd>Enter</kbd> to start a new line without sending. To try another approach and keep the original conversation, type `/fork` and continue in the copy.

## Find a command in the message box {#commands}

Type <kbd>/</kbd> and a few letters to narrow the list. Press <kbd>Enter</kbd> to run the highlighted command. In the table, a name in square brackets is optional. Replace text in angle brackets with your own. Leave out the brackets when typing.

| To do this | Type |
|---|---|
| Request a summary of earlier messages to make room for more. See [Conversation length](../use/models.md#watch-the-context). | `/compact` |
| Archive the conversation and start a new one in the same workspace. | `/clear` |
| Copy the conversation into a new one and open it. See [Copy a conversation](../use/conversations.md#copy-a-conversation). | `/fork [name]` |
| Explore the workspace and write or refresh `OVERVIEW.md` at its root. | `/init` |
| Turn the conversation into a reusable skill. See [Skills and plugins](../customize/skills.md). | `/create-skill <name>` |
| Check your setup. This sends one short test request to your default model if configured. See [Troubleshooting](../help/troubleshooting.md). | `/doctor` |
| Use that skill for your request. Each of your skills is in the list under its name. | `/<skill>` |

You can also type these commands directly. They have buttons in the app and do not appear in the list.

| To do this | Type |
|---|---|
| Turn **Plan** mode on, or back to **Manual** if it is on. | `/plan` |
| Turn **Accept Edits** mode on, or back to **Manual**. | `/accept-edits` |
| Turn **Auto** mode on, or back to **Manual**. | `/auto` |
| Stop the running reply. | `/stop` |
| Draft a workflow from the conversation. See [Workflows](../workflows/workflows.md). | `/saveworkflow [name]` |

## Keyboard shortcuts

Press <kbd>?</kbd> anywhere outside a text box, or click the keyboard icon at the top right, to see the shortcuts in the app.

### Everywhere

| Keys | What they do |
|---|---|
| <kbd>?</kbd> | Show the shortcuts list. |
| <kbd>Esc</kbd> | Close a dialog, or cancel editing a message. |

### In the message box

| Keys | What they do |
|---|---|
| <kbd>Enter</kbd> | Send the message. |
| <kbd>Shift</kbd> + <kbd>Enter</kbd> or <kbd>Ctrl</kbd> + <kbd>Enter</kbd> | Start a new line. |
| <kbd>/</kbd> | Open the command list. |

### In the model picker

| Keys | What they do |
|---|---|
| <kbd>1</kbd> to <kbd>9</kbd> | Switch to the model with that number. |

### In the desktop app

| Keys | What they do |
|---|---|
| <kbd>Ctrl</kbd> + <kbd>N</kbd> | New conversation. |
| Ctrl + mouse wheel or Ctrl + plus/minus | Zoom the desktop interface. Press Ctrl + 0 to reset it. |
| <kbd>Ctrl</kbd> + <kbd>Shift</kbd> + <kbd>O</kbd> | Choose a workspace. |
| <kbd>Ctrl</kbd> + <kbd>,</kbd> | Open settings. |
| <kbd>Ctrl</kbd> + <kbd>W</kbd> | Leave the conversation and start a new one. |
| <kbd>Ctrl</kbd> + <kbd>F</kbd> | Find in the page. In a partially loaded conversation, only loaded messages are searched. Scroll up to load more. <kbd>F3</kbd> and <kbd>Shift</kbd> + <kbd>F3</kbd> go to the next and previous match. |
| <kbd>Alt</kbd> + <kbd>←</kbd> / <kbd>Alt</kbd> + <kbd>→</kbd> | Back to the previous page, or forward again. |
| <kbd>Ctrl</kbd> + <kbd>/</kbd> | Show the shortcuts list. |

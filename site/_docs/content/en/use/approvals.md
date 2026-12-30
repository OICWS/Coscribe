---
title: Choose when Coscribe asks you
description: Approve one action, give access for a conversation or save it for later. Check what a script can reach before approving it.
---

Suppose Coscribe asks to edit the original sales sheet and you want a copy. While the approval card is waiting, type “Keep the original and save the changes in a new file.” This declines the current action and tells Coscribe what to do next.

The permission mode controls when Coscribe asks you. Check the [workspace](../workspaces/workspaces.md) for folder permissions and the approval card for script isolation.

## Choose a permission mode {#the-four-modes}

Click the mode button below the message box. Choose **Manual** to review edits first or **Plan** to see the proposed steps before work begins.

| Usual options | What happens |
|---|---|
| **Manual** | Coscribe asks before edits and most commands. |
| **Accept edits** | Coscribe can edit and delete workspace files without asking. Running code or acting on another service may still need approval. |
| **Plan** | Coscribe gathers information and submits a [plan](plans.md) for approval before making changes. |
| **Auto** | A reviewer model approves routine actions and blocks risky ones. You may still be asked when the decision is unclear. |

If you switch modes during a reply, the change takes effect when the reply ends. Set the default for new conversations under **Settings › General › Default mode**.

> [!WARNING]
> **Bypass permissions** appears only if **Allow bypass permissions mode** is on in **Settings › General**. It can run even risky commands without asking. Workspace blocking rules still apply.

## Respond to an approval card {#approve-an-action}

The card shows the file Coscribe wants to write or the script or command it wants to run. Check the file name and the proposed action. If the card has scrolled out of view, click **Show** above the message box.

- **Approve** allows just this action.
- **Deny** declines it. To explain why, type your reason in the message box instead.
- **Allow for this task** appears for commands and edits in the code module. It allows similar actions for the rest of the task.
- If you see **Allow … in this chat**, it covers similar uses of the named tool or program in this conversation. For one action only, choose **Approve**.

> [!IMPORTANT]
> On Windows, an isolated script can use only the conversation’s folders and cannot delete or rename files there. It can go online only if the workspace has **Any site** and **Scripts may reach the internet too** enabled.
>
> **Not isolated** means the script will run with your Windows account’s permissions and can reach files outside the workspace. Hover over the badge for the reason and read the script before deciding.

## Give access to another folder {#give-access-to-another-folder}

To check last month’s sheet just once, select **Read only** on the folder card, then click **Only this chat**. The other access levels are **Read and write** and **Read, write and delete**.

- **Allow** adds the folder to this workspace and the shared **Allowed folders** list for future use.
- **Only this chat** grants access for this conversation only.
- **Save in my workspace instead** appears when writing a file. It keeps the file in your workspace.
- **Don’t allow** declines access.

This card never requests an entire drive or your home folder.

## When a script needs a package {#install-a-package-for-a-script}

The **Install a Python package** or **Install a Node.js package** card names the package and explains why it’s needed. **Install** adds it to Coscribe’s own environment. **Not now** declines it for this conversation. If installation fails, click **Details** for the installation log.

## Answer a question {#answer-a-question}

If the card asks a question, such as which layout to use, click an option or type your own answer.

---
title: Your first conversation
description: Ask Coscribe to make a file, review the proposed changes and open the result.
---

Once you’ve [connected an AI service](providers.md), try a small task. You can use the example below without attaching a file.

## Tell Coscribe what you need {#describe-a-task}

Choose **Manual** below the message box so you can review changes. Paste this request and press <kbd>Enter</kbd> to send it.

> Make a new Excel workbook called `Orders.xlsx`. We ordered 12 boxes of tea at $5 each and 8 bags of coffee at $10 each. Show the quantity, unit price and cost for each item. Use a formula for the total.

To use your own files, drag them into the window or click **+** at the bottom left of the message box. If a file is already in your workspace, you can name it in your request. Say whether to change the original or save a new copy.

## Review the work and open the file {#watch-it-work}

1. If Coscribe asks for approval, read the card in the conversation. Check which file it wants to write and where. Click **Approve** to continue or **Deny** to decline.
2. When the file appears above the message box, click it to preview it. For the example, check that the total is $140. Click the total cell to see its formula.
3. To make a change, reply in the same conversation. Try “Add a column for delivery dates and leave it blank.”

For larger tasks, you may see a checklist. You can send another message while Coscribe works. It reads your note at the next step. The stop button on the right of the message box stops the task and keeps the work already done.

## When Coscribe asks for approval {#permission-modes}

Use the mode button below the message box. Start with **Manual** or **Plan**.

| Mode | What to expect |
|---|---|
| **Manual** | Asks before edits and most commands. |
| **Plan** | Proposes a plan for you to approve before editing. |
| **Accept edits** | Can edit or delete workspace files without asking. Running scripts or taking external actions may still require approval. |
| **Auto** | A second AI reviews actions, allows those it judges lower risk and blocks others. It rarely asks you. |

If you enable **Allow bypass permissions mode** in **Settings › General**, you can also choose **Bypass permissions**. This skips approval prompts even for dangerous commands.

> [!IMPORTANT]
> Coscribe’s file tools can write to your workspace and other folders you give it permission to write to. A script running [without isolation](../workspaces/workspaces.md#scripts-and-isolation) has your Windows permissions and can reach files outside those folders.

## Commands and shortcuts {#commands-and-shortcuts}

- Press <kbd>Shift</kbd> + <kbd>Enter</kbd> for a new line.
- Type <kbd>/</kbd> to see commands such as making a copy of a conversation.
- Press <kbd>?</kbd> or click the keyboard icon at the top right to see all shortcuts.

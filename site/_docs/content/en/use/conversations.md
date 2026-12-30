---
title: Send files and change a request
description: Attach a sheet, add instructions while Coscribe works, stop a reply or try a second version in a copy of the conversation.
---

Drag a sales sheet into the conversation and ask, “List this month’s sales by store. Put the top three first and keep the original sheet.” Press <kbd>Enter</kbd>. If you forgot a detail, you can send another message such as “Show all figures in units of 10,000 yuan.”

## Send messages and files {#send-messages-and-files}

You can also attach files or pictures with **+** at the bottom left of the message box. Coscribe saves uploaded files in the workspace’s `.coscribe/uploads/` folder so you can reopen them. Each conversation has its own history, model, permission mode and workspace.

When you reopen some long, text-only conversations, the latest messages appear first. Scroll up to load earlier messages. This partial view excludes chats with plans, tool calls, attachments or compacted history.

## Add instructions while Coscribe works {#add-to-a-request-while-it-works}

Send new instructions, pictures or files without waiting for the reply to finish. Coscribe reads your additions before its next step. While an addition is waiting, click **Send now** to send it immediately. To change it, clear the message box and click **Cancel and edit message**.

> [!IMPORTANT]
> When a card is waiting for you, your message responds to the card. For a question, your text is the answer. For an approval, it declines the action and gives your reason.

## Stop the current reply {#stop-a-reply}

Click **Stop** on the right of the message box. Work already done is kept. Tell Coscribe what to do next if you want to continue.

Background scripts and commands keep running. Click the count below the reply to open **Background tasks** and stop them separately.

## Change or take back a message {#rewind-or-edit-a-message}

Hover over a message you sent to see the time and three buttons.

- **Edit** changes the text. **Save** removes later exchanges and sends the new text.
- **Rewind to here** removes that message and everything after it and puts the original text back in the box.
- **Copy** copies the text.

> [!WARNING]
> Rewinding removes only the conversation history. It cannot undo file changes, reverse commands or recall messages sent through connectors. The button’s tooltip warns you about these changes.

You cannot rewind or edit while a reply is running or a card is waiting for you. You also cannot rewind or edit messages from before a `/compact`.

## Try another approach in a copy {#copy-a-conversation}

Type `/fork` to copy and open the conversation. Use `/fork Q3 draft B` to name the copy. Both conversations share the same files. Choose different file names to keep both versions of a report.

## Make space in a long conversation {#keep-a-long-conversation-going}

Type `/compact` to request a summary and make room to continue. If the history exceeds the model’s context window or the model returns an empty summary, Coscribe keeps the existing history. For a context limit, try a model with a larger window.

Type `/clear` to archive the conversation and start a new one in the same workspace.

## Ask a side question {#ask-a-side-question}

Click the two speech bubbles in the toolbar to open **Side chat**. Even while a reply is running, you can ask “Which sheets have we used so far?” It sees the current conversation and keeps your side questions separate. Closing the panel clears its messages.

## Show or hide the details {#simple-or-detailed-view}

Under **Settings › General › Conversation view**, choose **Simple** for the reply and a single progress line such as “Reading”. Choose **Detailed** to see each step. Both views show cards that need your answer or approval.

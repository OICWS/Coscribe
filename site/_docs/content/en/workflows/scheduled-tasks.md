---
title: Schedule a recurring report
description: Try a report once, set a weekly schedule and find the results of each run.
---

For a sales briefing before Monday’s meeting, open **Scheduled › New task › Set up manually**. Name the task “Monday sales briefing”. In **Instructions**, tell Coscribe where to look and what to include.

> Read last week’s sales sheet in the Weekly Sales folder. List sales and the number of refunds by store. Mark missing figures as “To check” and leave the original sheet unchanged.

## Create a task {#create-a-task}

1. Choose a [workspace](../workspaces/workspaces.md) with access to the sheet under **Workspace**. Under **Model**, choose **Default model** to use the one in your settings.
2. Start with **Manual** under **Frequency**, review **Permissions** and save. Click **Run now** to try the task.
3. Check the dates and amounts in the report. Use the pencil to edit the task, set the frequency to **Weekly**, choose Monday and a time before the meeting, then save.

With written instructions, the model decides which steps to take each time. To draft the task in a conversation, choose **Create with Coscribe** under **New task**. Describe the job or walk through it once, then click **Review & save** on the draft card.

For the same steps each time, choose **Build a workflow** to create a [workflow](workflows.md). After a job in a conversation, you may also see **Save as workflow** on the **Save this job?** card. To keep instructions for future reference, choose **Save as skill**. See [Skills](../customize/skills.md).

## Keep a web page the same size {#browser-viewport}

A site can move **Export** into a menu when the window gets smaller. Open **Browser viewport** in the task editor to keep the AI suggestion or choose a page size in CSS pixels. New tasks start at 1280 × 768 if no size was suggested.

The list includes five common sizes and any other size saved for the task or suggested by the AI. Keep the size that worked during testing to avoid moving buttons.

With **Keep the page size fixed** on, a smaller panel shows part of the page. The task can still click beyond that edge. If you take over, the page scales to fit the panel so you can reach the controls. The task tab uses 100% zoom for the run and restores your site zoom when it ends.

Changes apply to the next run. Older tasks keep their previous layout until you turn this on. The setting leaves ordinary chats and site permissions unchanged.

Display scaling can round a page dimension by one pixel. If the page size differs, Coscribe reports both sizes before continuing with a click. Choose a size tested on this display and run the task again.

## Choose when it runs {#choose-when-it-runs}

| **Frequency** | When it runs |
|---|---|
| **Manual** | Only when you start it |
| **Hourly** | Once an hour |
| **Daily** or **Weekdays** | Every day or Monday to Friday at the time you choose |
| **Weekly** | On your chosen day and time each week |
| **Monthly** | Every month from the date and time you choose |

A workflow can also run every few minutes or [start when a file arrives or another event occurs](workflows.md#start-on-an-event).

## Choose when to approve actions {#choose-what-it-may-do-without-you}

A task that follows written instructions has its own **Permissions** and **Most steps** settings. **Most steps** limits the number of steps in each run.

| Setting | What happens when an action needs approval |
|---|---|
| **Ask before every action** | The run pauses for your approval. |
| **Automatically approve** | Coscribe creates and edits files on its own. Before running code or using a connector, a reviewer model checks whether the task needs that action. The run skips actions the reviewer declines. |
| **Never ask** | The run continues without asking. Blocking rules still apply. This requires **Allow bypass permissions mode** in **Settings › General**. While it’s off, the task uses **Automatically approve**. |

> [!WARNING]
> With **Never ask**, the task can run code and use connectors without asking. Use this setting only for tasks whose instructions you trust.

## Keep the app running {#keep-the-app-running}

On Windows, closing the window normally leaves Coscribe running in the system tray so tasks can continue. Choose **Quit** in the tray menu to exit. If you turn off **Keep running in the background** in **Settings › General**, closing the window exits the app.

If a scheduled run was due while Coscribe was closed, it runs once when the app restarts.

## Read reports and handle pauses {#follow-the-runs}

Open **Scheduled** and choose a task to see its next run and recent history. Choose **All workspaces** to see tasks outside the current workspace. Use the switch beside the status to pause or resume the schedule. Use the pencil to change the name or timing.

Open a run to see its conversation and report. **Needs approval** means Coscribe is waiting for your decision. **Waiting** means the run is on hold. Other statuses are **Running**, **Completed**, **Failed** and **Stopped**.

- **Files › This run** lists recorded inputs and files read or produced. These links open the original files using your current folder permissions.
- Under **Settings › General › Notifications**, choose alerts for every finished run or just for failures and runs that need you. Click a notification to open that run.

## Pick up where the last run left off {#remember-between-runs}

To follow up on unresolved items from last week, turn on **Remember between runs** on the scheduled task’s page. Each run leaves notes on its progress, where it stopped and what changed. Turn it off to start the next run without these notes.

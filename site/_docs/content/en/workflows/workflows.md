---
title: Save recurring work as a workflow
description: Set up a monthly sales report, reuse the calculations and choose where AI can help.
---

If you prepare a sales report every month, [choose where you want AI to help](#kinds-of-steps).

- **Same spreadsheet every month?** Run fixed steps to total sales by store without using AI.
- **Need a short summary?** Keep the calculations and ask AI to write just the summary.
- **Sales dropped unexpectedly?** Choose which records AI can read, then let it investigate and show you the evidence.

## Save the steps and try them once {#make-a-workflow}

In a conversation, attach a sales sheet covering this month and last month. Try this request.

> Total this month’s sales by store. List the three stores with the biggest changes from last month. Save a separate monthly report and keep the original sheet.

Check the results. Choose **Save as workflow** on the **Save this job?** card or in **Task details** to draft steps from the conversation. You can also type `/saveworkflow Store report`. The name is optional.

1. Check the inputs, calculations and destination in the draft. Set **Frequency** to **Manual** and save.
2. In **Steps**, look under **Inputs** for the sales sheet. If it’s missing, click **Add an input** to add a file input. Click **Save inputs**, then use that input in the step that reads the sheet.
3. Click **Run now** and select a copy of the sheet when prompted. Check the results before you [schedule the report](scheduled-tasks.md).

To start from scratch, choose **Scheduled › New task › Build a workflow**. Give it a name and a schedule, save it, then add steps. **Run now** becomes available once the workflow has steps.

## Find and change your steps {#the-workflow-page}

- **Overview** shows the schedule, inputs, access and where the workflow waits for you. Click **Show the flowchart** to see the sequence.
- **Steps** lets you add, edit and reorder steps. Switch to **Flowchart** to follow each path.
- **Runs** lists past runs and their reports.
- **Settings** holds the schedule, workspace and permissions. Allowed steps run without asking each time, unless a [workspace rule](../workspaces/folder-settings.md#permission-rules) blocks the action or asks you first. Insert an **Approval** step wherever you want to review the work.

If the workflow uses a browser, open **Settings › When it runs › Change** to [set the page size](scheduled-tasks.md#browser-viewport). Older workflows keep the original minimum width of 1280 pixels and follow the panel height until you choose a fixed size.

## Choose where AI helps {#kinds-of-steps}

You can combine these three approaches in the same report.

- **Repeat the calculations.** If the sheet has the same layout each month, use **Tool** to read it, **Script** to calculate totals with a Python script you’ve reviewed, and **Check** to verify the totals. These steps can run without asking a model to make decisions.
- **Ask AI for a summary.** Keep the calculations and add a **Model** step. Ask it to return two fields based on the totals, “Main changes” and “Items to check”. Each time this step runs, it makes one model call.
- **Ask AI to investigate a change.** If stores send different records, give an **Agent** step a goal such as “Find the refunds for the store with the biggest change.” Choose **Within limits** and list the tools, folders and sites it can use. Add an **Approval** step to review the findings before continuing.

In **Steps**, choose **Add a step** to see more options.

| What you need | Step |
|---|---|
| Ask for the month or pause for a decision | **Ask you** collects a value for later steps. **Approval** waits for your go-ahead. |
| Wait for a file, a specific time or a period of time | **Wait** |
| Keep a list of stores already processed for the next run | **Remember** |
| Run another task and use its results | **Run a task** |
| Pick between two paths or choose one of several | **If / otherwise** or **Choose a path** |
| Repeat the same steps for every store | **For each** |
| Run 2 to 6 groups of steps in parallel, then continue | **At the same time** |

## Decide what happens if a step fails {#autonomy}

For steps that support retries, you can set how many times to try again. If it still fails, choose **Stop the run**, **Skip it and go on** or **Run other steps instead** to follow a backup sequence you’ve saved.

Under **Settings › If a step stops working**, choose how much freedom AI has to adapt. **Match the steps** automatically selects the lowest level your saved steps need.

| Setting | What it allows |
|---|---|
| **Fixed** | Only saved steps run. By default, a failure stops the run and alerts you. Any **Model** step you included still calls a model. |
| **Self-healing** | If a site changes and a browser step fails, AI can try to complete that step on the new page. |
| **Proactive** | An **Agent** can decide how to do its part. AI can add steps after a failure. New actions that change something wait for your approval. |
| **Autonomous** | AI can decide how to do the whole task, subject to the task’s permissions. |

An **Agent** step needs at least **Proactive**. An agent set to **Whole task** needs **Autonomous**. Options below what your steps require are unavailable. If Coscribe works around a website change, it may suggest updated steps for you to review.

## Start when a file arrives {#start-on-an-event}

To run the report when you drop a sales sheet into a folder, first give the workflow a file input. Set **Frequency** to **When a file arrives in a folder** and select the **Folder to watch**. Optionally enter a **File name pattern**. Each new file starts a separate run with that file as input. Files that arrived while Coscribe was closed are picked up when it restarts.

Three other options are available.

- **Every few minutes** runs the workflow at regular intervals.
- **When something new shows up in a connector** checks your chosen connector every few minutes. The first check marks existing items as seen. Each new item starts a run.
- **When a program sends it an event** lets a program on the same computer send a request with a key to the address shown. Click **Wait for a sample** to choose which parts of the next request supply the inputs. The address only accepts requests from your computer.

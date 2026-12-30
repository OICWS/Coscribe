---
title: Choose a workspace and folders
description: Pick where to save reports, which folders to keep read-only and which websites Coscribe can use.
---

For monthly reports, use Report Drafts as the main folder and add Sales Records as read-only. Coscribe’s file tools can then save drafts in one folder and read the original figures in the other.

## Choose a folder for this conversation {#pick-a-workspace-for-a-conversation}

1. Click the workspace name below the message box. Pick an existing workspace or choose **New workspace**.
2. For a new workspace, enter a name and choose the **Folder** where reports should go. New files, screenshots and artifacts go in this main folder.
3. If the original sheet is elsewhere, [add its folder](#allowed-folders) and check that access is **Read only**.

Each conversation uses one workspace. If you don’t choose one, it uses **Default**. **Sessions** shows conversations in the active workspace. Select **All workspaces** to browse or search across workspaces.

## Change what a workspace can use {#edit-a-workspace}

Open **Settings › Workspaces** and choose **Edit** from a workspace’s **⋯** menu. You can also choose **New** to create one. Open a setting to review or change it.

| Setting | What you can change |
|---|---|
| **Allowed folders** | Which other folders the workspace can use. Each workspace selects its own folders. |
| **Sites** | Which sites Coscribe may open and when the [built-in browser](../use/browser.md#allow-a-site) should ask. |
| **Secrets** | Which saved secrets the workspace may send in web requests. The model cannot see their values. |
| **Scripts and commands** | Whether it can run Python and Node.js **Scripts**, and **Commands**. |
| **Environment variables** | Values passed to scripts and commands. |

Under **Sites**, choose how much web access to give the workspace.

- **None** disables web searches, opening pages, downloads and browser actions. Isolated scripts stay offline.
- **Listed sites** limits opening pages, downloads and browser actions to listed sites and their subdomains. Web search still works. Isolated scripts stay offline.
- **Any site** allows access to any site. List individual sites to set their browser permissions. Isolated scripts also need **Scripts may reach the internet too** turned on to go online.

These settings don’t take the whole computer offline. If you use a hosted model, its provider still receives messages, relevant file contents and tool results included in requests.

## Keep source files read-only {#allowed-folders}

Under **Settings › Workspaces › Manage**, open **Allowed folders** for the shared list. Each folder has an access level of **Read only**, **Read and write** or **Read, write and delete**.

In the current workspace’s **Allowed folders**, choose **Use an allowed folder** to pick one from the list. **Add new folder…** adds a folder with read and write access by default. To protect the source sheet, set its folder to **Read only** in the shared list before using it.

Removing a folder from the shared list removes access from every workspace that selected it. A temporarily missing folder, such as one on an unplugged drive, is marked and can be used again when it returns.

For one conversation only, choose **Only this chat** when a [folder request](../use/approvals.md#give-access-to-another-folder) appears.

## Check whether a script is isolated {#scripts-and-isolation}

On Windows, Coscribe checks whether it can isolate scripts. An isolated script can use only the conversation’s folders and cannot delete or rename files there. To let it reach the internet, select **Any site** and enable **Scripts may reach the internet too**.

> [!WARNING]
> If the check fails, scripts stay off. Turning on **Run scripts without isolation** under **Scripts and commands** for this workspace lets scripts run with your Windows account’s permissions. They can reach files outside the workspace. Check for **Not isolated** on the approval card and read the script before approving it.

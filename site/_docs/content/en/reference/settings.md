---
title: Find a setting
description: Choose the model for new conversations, allow access to a folder, or keep scheduled tasks running when you close the window.
---

Click the gear at the top right to open **Settings**. In the desktop app, you can also press <kbd>Ctrl</kbd> + <kbd>,</kbd>. Search at the top by the setting’s name. In the Simplified Chinese interface, you can search in Chinese or English.

| I want to… | Where to go |
|---|---|
| Start new conversations with a different model | **General › Default model** |
| Add a model service or enable a model | **Providers** |
| Read another folder | **Workspaces › Allowed folders**, then select the folder in the workspace |
| Keep scheduled tasks running after closing the window | **General › Keep running in the background** |
| Get alerts only when a task fails or needs me | **General › Notifications › Problems only** |

## General · Appearance, conversations and notifications {#general}

| Setting | What it does |
|---|---|
| **App language** | Change the interface language. Replies still follow the language you use. |
| **Theme** | Light, dark, or the same as Windows. |
| **Interface font** | Inter is the default for menus, panels and conversations. You can choose Figtree or System. Chinese characters use a local font. This setting does not change Office documents. |
| **Panel layout** | Flexible lets you arrange several tools. Tabbed places them in one resizable side panel. |
| **Zoom** | In the desktop app, choose an interface size from 50% to 200%. The main window and detached panels share the saved size. |
| **Motion** | **Reduced** cuts animation in streaming replies and elsewhere. |
| **Conversation view** | **Simple** shows each reply without the steps behind it, and one line saying what Coscribe is doing. **Detailed** shows every step. |
| **What should Coscribe call you?** | The name in the greeting on the home screen. |
| **Default model** | The model a new conversation starts with. Each conversation can switch from its own model picker. |
| **Default mode** | The [permission mode](../get-started/first-conversation.md#permission-modes) a new conversation starts in. |
| **Global instructions** | What Coscribe should always know. See [Instructions](../customize/instructions.md). |
| **Prompt suggestions** | See a suggested message after each reply. Press <kbd>Enter</kbd> to send it or <kbd>Tab</kbd> to edit it. Suggestions use a few extra tokens. |
| **Background agents** | Let other assistants work in the background while you chat. This can increase model usage considerably. |
| **Archive inactive conversations** | Archives conversations after 7, 30 or 90 days without activity, or never. A conversation that is open or has work running is never archived. |
| **Version** (desktop app) | Shows the running app version. |
| **Check for updates** (desktop app) | On by default. Explicitly identified stable builds check public release information at launch; beta and unknown builds do not check. Turn it off to stop these checks. No automatic download or installation. |
| **Keep running in the background** | Closing the window keeps Coscribe in the tray, so scheduled tasks still run. Off, closing the window quits. |
| **Notifications** | **All** task runs, **Problems only** (a run failed or is waiting for you), or **Off**. **Off** also silences update notices. |
| **Draw attention when Coscribe needs you** | Flashes the taskbar button when a reply finishes or Coscribe waits for you, and the window isn't in front. |
| **Keep computer awake while Coscribe works** | Stops the PC from sleeping during a reply, so long tasks can finish. The display can still turn off, and closing the lid still sleeps it. **Keep awake on battery power** does the same on battery. |
| **Proxy** | Choose **System** or **No proxy**, or use **Manual** to enter the address, hosts to reach directly, username and password. |
| **Problem report** | Saves a file for whoever helps you, after you read it. See [Report a problem](../help/troubleshooting.md#report-a-problem). |

## Workspaces · Folders and access {#workspaces}

Choose **New** to add a [workspace](../workspaces/workspaces.md). To edit or delete one, open the **⋯** menu beside its name.

Use **Allowed folders** to add a folder and choose its permissions. Then select the folder in each workspace that needs it. See [Allowed folders](../workspaces/workspaces.md#allowed-folders).

## Providers · Model services {#providers}

Add a model service and choose which of its models to enable. See [Connect a model](../get-started/providers.md).

## Capabilities · Files and tools {#capabilities}

| Setting | What it does |
|---|---|
| **Create and edit files** | Lets Coscribe write and change files in its workspace's folders. Off, it only reads them and answers in the conversation. |
| **Artifacts** | Open Docs, Slides, designs and dashboards beside the conversation. See [Artifacts](../office/artifacts.md). |
| **Run scripts** | Let Coscribe use Python or Node.js for more complex tasks. If the Windows isolation check fails, scripts stay off unless you choose to run them with your account’s permissions. See [Scripts and isolation](../workspaces/workspaces.md#scripts-and-isolation). |
| **Run commands** | Allow cmd or PowerShell commands, such as running an installer. Check **Command sandbox** and **Private folders** for access limits. Commands outside the sandbox run with your account’s permissions. |
| **Chats can hand tasks to Code** | Lets a conversation give a coding job to Codex, a coding agent. **Model for code** picks its model. **Change files without asking** lets it edit without asking for each change. |
| **Python for scripts**, **Packages for scripts** | Which Python runs scripts, and extra Python and Node.js libraries they may use. |
| **LibreOffice**, **Codex** | Optional downloads, which you install, update or remove here. LibreOffice makes page previews. |

## Secrets · Save and use keys {#secrets}

Add a key or token once, give it to the workspaces that need it and specify which hosts may receive it in web requests. Coscribe stores these secrets in Windows Credential Manager and keeps their values out of messages, tool results and logs.

> [!IMPORTANT]
> The model cannot read the value through these records. A program running with your Windows permissions could still read the credential store directly. Check the source before running local programs.

## Browser · Site access, logins and browsing data {#browser}

In the desktop app, **Open links in built-in browser** controls where links open on this device. Choose **Open Workspaces** to manage the sites the assistant can visit in each workspace.

**Allowed for this chat** appears only when a chat has temporary site access. Choose **Revoke** beside a site and chat to [take back that permission](../use/browser.md#allow-a-site). Quitting Coscribe clears all temporary grants.

Manage logins saved on this device under **Login information**. **Clear browsing data** clears the cookies and site data shared by all chats on this device and signs you out of sites in Coscribe’s browser. Saved logins, site permissions and your own browser are unaffected.

## Activity · Decisions and changes {#activity}

Review tool approvals, rejections and settings changes recorded on this computer. Times are local.

## Storage · See and free space {#storage}

**Storage** lists what Coscribe keeps on your computer, where it is and how much space it takes. Documents in your own folders aren't counted. The sizes are added up when you open the page, so a large folder can take a moment.

| Group | What you can do |
|---|---|
| **Can be cleared** | Choose **Clear…** to delete unused page previews, the full text of long script results, temporary files or old logs. Previews that a conversation still shows are kept. |
| **In your folders** | **Uploaded files** are copies of what you attached. Choose **Choose files…** to see which conversations use each one and move some to the Recycle Bin. |
| **Can be removed and installed again**, **Managed elsewhere** | **Manage** opens the page where you remove them. |
| **Needed by Coscribe** | Shown so you know what takes space. Key files are listed by size only. |

Nothing is cleared while Coscribe is working or waiting for your answer. Clearing can't be undone, except for files moved to the Recycle Bin.

## Plugins and design systems {#skills-connectors-design-systems}

See [Skills and plugins](../customize/skills.md), [Connectors](../customize/connectors.md) and [Design systems](../customize/design-systems.md).

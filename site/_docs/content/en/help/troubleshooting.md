---
title: Fix common problems
description: Find out why a reply stopped, a file won’t open or a scheduled task didn’t run. Check your settings or share a failure report.
---

Start with the symptom below. To check your setup, type `/doctor` in a conversation. **If you have a default model, this check sends it one short test request.**

## Common problems {#common-problems}

### A reply fails or never comes {#a-reply-fails-or-never-comes}

1. Open **Settings › Providers** and check the model name, service address and API key. For a local model, check that its server is running.
2. If your company network requires a proxy, check **Settings › General › Proxy**. Ask your IT team if you’re unsure whether the network allows access to the provider.
3. Type `/doctor` and check **Model**. It tests the default model.

### A file won’t open or changes are missing {#coscribe-cant-open-a-file-or-folder}

Save your changes in Word, Excel or PowerPoint before asking Coscribe to continue. It can see only saved changes. When it detects a change, it reads the file again and edits the updated version.

If access is denied, check the file location. Coscribe’s file tools use the workspace and folders you allow. If the prompt names the right folder, grant access there or [add the folder to the workspace](../use/approvals.md#give-access-to-another-folder).

### Scripts don’t run {#scripts-dont-run}

Check **Run scripts** in **Settings › Capabilities**. Type `/doctor` and look at **Python for scripts** and **Script isolation**. If the isolation check failed, run it again in workspace settings. Running scripts without isolation gives them your Windows account’s permissions.

### A connector stops working {#a-connector-stops-working}

Open the service in **Settings › Connectors**. Choose **Retry** if it is disconnected or **Sign in** if your sign-in expired.

### A scheduled task didn’t run {#a-scheduled-task-didnt-run}

Check that the task is active. Coscribe must be running in a window or the system tray. To keep it running when you close the window, enable **Keep running in the background** in **Settings › General**. If a task was due while Coscribe was closed, it runs once at the next start. See [Scheduled tasks](../workflows/scheduled-tasks.md).

## Read the check results {#run-a-check}

Type `/doctor` in a conversation. The results card lists problems first and links to the settings you can change.

| Check | What it looks at |
|---|---|
| **Model** | Whether the default model answers. If it fails, check the provider's key, address and model name, or the network and [proxy](../reference/settings.md#general). |
| **Python for scripts** | Whether a Python is there for scripts. If not, download Coscribe's own under **Settings** › **Capabilities**. |
| **Node.js for scripts** | Whether `node` and `npm` are installed, for scripts in Node.js. Install them from [nodejs.org](https://nodejs.org) if you need them. |
| **Office conversion** | Whether Microsoft Office or LibreOffice is there to make page previews and convert documents. If neither is, install Office or download LibreOffice under **Settings** › **Capabilities**. |
| **Browser** | Whether Microsoft Edge or Google Chrome is installed, for the browser panel and page pictures. |
| **Script isolation** | Shows the last test result. If it failed, scripts are off by default. Run the test again in workspace settings. |
| **Command sandbox** | Shows whether commands run in a sandbox. Commands outside it run with your Windows permissions. |

## Report a problem {#report-a-problem}

On [GitHub](https://github.com/OICWS/coscribe/issues/new), describe what you wanted, what happened and what `/doctor` showed. Leave out API keys and private files.

To include a problem report, type `/doctor` and select **Save a problem report…** on the results card. It is also under **Settings › General**, and on the screen that says “Something went wrong”. The report holds your Coscribe and Windows versions, the check results and where Coscribe failed. It leaves out keys, passwords, conversations, file names and the wording of errors. You see the whole file before you save it, and you can add what happened in your own words. Coscribe doesn’t send it.

If Coscribe doesn’t open, select **Save a problem report…** on the screen that says it couldn’t start. That report has no check results or words of your own. It says how the start ended and where Coscribe failed.

To include a failure record, right-click the conversation in the sidebar and select **Export a failed turn…**. The file includes the model, tool calls and failures, usage, elapsed time and the start of each tool error. Coscribe omits conversation text. Check the error excerpts and any notes you entered before sharing. You save the file and decide who receives it.

If you need the server log, look in `%APPDATA%\Coscribe\logs\coscribe-server.log`.

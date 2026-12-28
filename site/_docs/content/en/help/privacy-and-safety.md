---
title: Who can see my files and messages?
description: Check what leaves your PC, where Coscribe saves your data and which tools can change your files.
---

Before you summarize a spreadsheet with customer names, check which model the conversation uses and whether the task involves web searches, uploads or connected services.

## What leaves your computer {#what-leaves-your-computer}

[Local inference](../get-started/providers.md#run-a-model-on-your-pc) keeps model requests on your PC. **Searches, browser actions, connectors and [scripts with network access](../workspaces/workspaces.md#scripts-and-isolation) can still send data elsewhere.** Check each service’s retention policy before sharing work documents.

| When you ask Coscribe to… | Who receives what |
|---|---|
| Analyze a file with a hosted model | The model provider receives messages, relevant file contents and tool results. |
| Search the web | Only the search terms go to the search service. Paid search is on by default for direct connections to DeepSeek (US$0.75 per 1,000 successful searches) and Z.AI international (US$0.01 per search). See [how to turn it off](../get-started/providers.md#paid-search). Free engines can still receive the terms. |
| Visit a site in the [built-in browser](../use/browser.md) | The site receives page requests and any files you ask Coscribe to upload. |
| Add an event through a [connector](../customize/connectors.md) | The calendar service receives the event details. What other connectors send depends on the action. |

Turning off paid search in **Settings › Providers › Web search** affects `WebSearch` only. To read a page, `WebFetch` may still use a [separately billed DeepSeek fallback](https://api-docs.deepseek.com/guides/fetch/).

## What can change your files? {#what-keeps-actions-in-check}

- **File tools** write only to the [workspace](../workspaces/workspaces.md) and folders you grant write access to. Files deleted with these tools go to the Recycle Bin.
- **Scripts** run within the workspace’s allowed folders when Windows isolation works. If the check fails, scripts stay off by default. If you [run scripts without isolation](../workspaces/workspaces.md#scripts-and-isolation), they can reach other files using your Windows permissions.
- **Browser access** follows the workspace’s [site settings](../use/browser.md#allow-a-site).

> [!IMPORTANT]
> Your [permission mode](../use/approvals.md) determines when Coscribe asks. Read the proposed action before approving it. Even a single script or command outside isolation can do what your Windows account can do.

## Where your data is kept {#where-your-data-is-kept}

Coscribe runs on your PC without a Coscribe account or a cloud service of its own. It sends no usage records to its developers.

- Your files stay in their original locations, where Coscribe can edit them.
- Conversations, scheduled tasks, skills and settings are under `%APPDATA%\Coscribe`.
- API keys and [secrets](../reference/settings.md#secrets) saved through Settings go into Windows Credential Manager.
- Troubleshooting records include the model, tool calls, errors, usage and elapsed time. They omit conversation text and stay on your PC unless you share them.

## When you work with material from others {#things-to-watch-for}

An email, webpage or document can contain text intended to trick the model into taking other actions. Coscribe treats the text as source material, but a model can still make mistakes. Use **Never ask** and **Auto** with care when handling unfamiliar content. Only add skills, plugins and connectors from sources you trust.

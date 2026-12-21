---
title: Connect email and calendars
description: Look up an email, schedule a meeting or check a ticket. Choose when Coscribe needs your approval.
---

To find a free slot tomorrow, connect your calendar. You can let Coscribe check your schedule and have it ask before adding or deleting an event.

## Connect a service {#add-a-connector}

1. Open **Settings › Connectors › Discover**, choose your service and select **Connect**.
2. If your browser opens a sign-in page, sign in on the service’s own site. Coscribe never sees your password.
3. Back in **Settings › Connectors**, open the service under **Yours** to check the connection. Select **Retry** if it failed or **Sign in** if your sign-in expired.

If Coscribe offers a connection in a conversation, select **Connect** on the card. Coscribe continues your task once connected. Choose **Not now** to set it up later in Settings.

If you see **Needs setup**, follow the prompts to register an app with the service once. If your team has already done this, choose **Copy a message for your admin** and send the message to your administrator to request the setup file.

## Choose which actions need approval {#choose-what-it-may-do}

Under **Yours**, open the connector. **Read-only tools** lists actions that look up information. **Write/delete tools** lists actions that make changes. Choose a permission for each action.

| Choice | What happens |
|---|---|
| **Always allow** | Coscribe uses it without asking. |
| **Needs approval** | Coscribe asks you each time. See [Approvals](../use/approvals.md). |
| **Blocked** | Coscribe can't use it. |

When a connector returns a direct file link in chat, ask Coscribe to save the original. The file appears above the message box and in the workspace’s `downloads` folder. Downloads follow the workspace’s network settings. If a link expires, ask Coscribe to export the file again.

## Use a connector in a workflow

A connector's tools can be steps of a [workflow](../workflows/workflows.md), and a workflow can start when something new shows up in a connector. See [Start a workflow on an event](../workflows/workflows.md#start-on-an-event).

## If your service is missing from the list {#add-a-custom-connector}

Coscribe uses the Model Context Protocol (MCP) to connect to services. If the service gives you an MCP server address or a command to start it, open **Settings › Connectors**. Choose **Add › Add custom connector** and give it a name.

- **For a web address**, enter the **MCP server URL** and any required headers. Choose **Insert a secret** to put a key in a header. The header shows `{{secret:NAME}}` and gets the value from [Secrets](../reference/settings.md#secrets).
- **For a command**, select **Run a local command instead**. Enter the command, such as `npx`, its arguments and any environment variables.

> [!WARNING]
> A local command runs with your Windows account’s permissions. Only add servers you trust.

## Connectors for one folder

A folder can bring its own connectors in `.coscribe/mcp.json`. They apply only in conversations that use that folder, once you've accepted its settings. See [A folder's own notes and rules](../workspaces/folder-settings.md).

## Use Coscribe tools in another app {#coscribe-mcp-server}

The Windows beta includes a connector client so Coscribe can use other services. To let another app use Coscribe’s tools, install the standalone [Coscribe MCP 0.2.0 server from PyPI](https://pypi.org/project/coscribe-mcp/0.2.0/). It is not part of the Windows portable ZIP. With [uv](https://docs.astral.sh/uv/), run:

```bash
uv tool install coscribe-mcp==0.2.0
```

Then follow the [client setup guide](https://github.com/OICWS/Coscribe/tree/main/office-agent/packages/coscribe-mcp#install-the-server).

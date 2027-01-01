---
title: Connect email and calendars
description: Look up an email, schedule a meeting or check a ticket. Choose when Coscribe needs your approval.
---

To find a free slot tomorrow, connect your calendar. You can let Coscribe check your schedule and have it ask before adding or deleting an event.

## Connect a service {#add-a-connector}

1. Open **Settings › Plugins › Find and add more plugins**. Select **Connectors** to filter the marketplace. Search by name or choose **Show all** beside **Popular plugins**. Open the service and select **Connect**.
2. If your browser opens a sign-in page, sign in on the service’s own site. Coscribe never sees your password.
3. Back in **Settings › Plugins**, choose **Connectors** and open the service to check its status. Saved services that are offline or waiting for sign-in appear under **Needs attention**. Select **Retry** if it failed or **Sign in** if your sign-in expired.

**Name in use** means a saved connector uses the same name for a different service. You can read the listing. To manage the existing connection, open **Your plugins** and check the service address.

If Coscribe offers a connection in a conversation, select **Connect** on the card. Coscribe continues your task once connected. Choose **Not now** to set it up later in Settings.

If you see **Needs setup**, follow the prompts to register an app with the service once. If your team has already done this, choose **Copy a message for your admin** and send the message to your administrator to request the setup file.

## Choose which actions need approval {#choose-what-it-may-do}

Open the connector in **Settings › Plugins** and select **Tool permissions**. Expand a tool to inspect its inputs. Search to narrow the list. A group change affects only the matches, and the menu shows how many tools will change.

| Choice | What happens |
|---|---|
| **Always allow** | Coscribe uses it without asking. |
| **Needs approval** | Coscribe asks you each time. See [Approvals](../use/approvals.md). |
| **Blocked** | Coscribe can't use it. |

When a connector returns a direct file link in chat, ask Coscribe to save the original. The file appears above the message box and in the workspace’s `downloads` folder. Downloads follow the workspace’s network settings. If a link expires, ask Coscribe to export the file again.

## Remove a connector {#remove-a-connector}

In **Settings › Plugins**, open the connector’s **…** menu and choose **Remove connector**. You can also open the connector and choose **Remove connector** there. Check the name before you select **Remove**. Choose **Cancel** to keep the connection as it is.

Removal clears the connection settings, saved tool permissions and local sign-in data for that connector. Your plugins stay installed. To use the tools again, add the connector and sign in if prompted. To revoke access at the service itself, use the service’s account settings.

## Use a connector in a workflow

A connector's tools can be steps of a [workflow](../workflows/workflows.md), and a workflow can start when something new shows up in a connector. See [Start a workflow on an event](../workflows/workflows.md#start-on-an-event).

## If your service is missing from the list {#add-a-custom-connector}

Coscribe uses the Model Context Protocol (MCP) to connect to services. Open **Settings › Plugins › Find and add more plugins**, then choose **Add › Add custom connector**. If you open a service declared by an installed plugin, Coscribe can fill in the name and address or local command for you. Check the details before continuing.

- **For a web address**, enter the **MCP server URL** and any required headers. Choose **Insert a secret** to put a key in a header. The header shows `{{secret:NAME}}` and gets the value from [Secrets](../reference/settings.md#secrets).
- **For a command**, select **Run a local command instead**. Enter the command, such as `npx`, its arguments and any environment variables.

> [!WARNING]
> A local command runs with your Windows account’s permissions. Only add servers you trust.

## Connectors for one folder

A folder can bring its own connectors in `.coscribe/mcp.json`. They apply only in conversations that use that folder, once you've accepted its settings. See [A folder's own notes and rules](../workspaces/folder-settings.md).

## Use Coscribe tools in another app {#coscribe-mcp-server}

The Windows beta includes a connector client so Coscribe can use other services. To let another app use Coscribe’s tools, install the standalone [Coscribe MCP 0.2.1 server from PyPI](https://pypi.org/project/coscribe-mcp/0.2.1/). It is not part of the Windows portable ZIP. With [uv](https://docs.astral.sh/uv/), run:

```bash
uv tool install coscribe-mcp==0.2.1
```

Choose your assistant in the [setup guide](coscribe-mcp.md) to see how to connect it or share the finished file.

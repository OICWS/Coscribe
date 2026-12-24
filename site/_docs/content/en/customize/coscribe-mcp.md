---
title: Make slides with your favorite work assistant
description: Choose an assistant to connect Coscribe MCP on your computer or hand off a finished file for review.
---

Download the SVG and PPTX from the street scene on the homepage. You can edit the PowerPoint file directly or ask a local assistant to rebuild it from the SVG.

The desktop apps for [Claude Cowork](#cowork), [ChatGPT Work](#chatgpt-work) and [WorkBuddy](#workbuddy) offer local tool settings. [Duet](#duet) and [Dots](#dots) can pass work to a connected assistant. Use [Microsoft Copilot](#microsoft-copilot) to review the exported file. Options depend on your app version and account permissions.

## Prepare a folder {#prepare}

1. Install [uv](https://docs.astral.sh/uv/getting-started/installation/), reopen your terminal and run `uvx --version`.
2. Create a folder such as `C:/CoscribeDemo`. Put copies of only the files you want to share with your agent in it.
3. Replace the sample path with the full path to your folder. On first use, `uvx` downloads [Coscribe MCP 0.2.0](https://pypi.org/project/coscribe-mcp/0.2.0/) and its dependencies.

> [!NOTE]
> The folder limit applies only to Coscribe MCP tools. Your agent may have other file permissions and may send content it reads to a model provider. Check its permissions and privacy settings first.

## Claude Cowork {#cowork}

[Prepare your folder](#prepare), then open **Settings › Developer › Edit Config** in Claude Desktop. If your menus differ, open `%APPDATA%\Claude\claude_desktop_config.json` on Windows. Use the configuration below for a new file. If you already have `mcpServers`, add only the `coscribe` entry inside it.

```json
{
  "mcpServers": {
    "coscribe": {
      "command": "uvx",
      "args": ["coscribe-mcp@0.2.0", "--root", "C:/CoscribeDemo"]
    }
  }
}
```

Save, fully quit Claude and reopen it. Ask a local Cowork task to list the shared files, then [build the street scene](#try-it). See [local connections in Cowork](https://support.claude.com/en/articles/15520349-use-claude-cowork-on-web-desktop-and-mobile) and the [configuration guide](https://modelcontextprotocol.io/docs/develop/connect-local-servers).

## Duet {#duet}

[Claude Duet](https://support.claude.com/en/articles/17631495-get-started-with-claude-duet) can message an existing Cowork task. Set up [Claude Cowork](#cowork) on your computer first. Ask Duet to send the [street scene request](#try-it) to that task. Return to your desktop to review permissions and the result. Duet’s cloud computer does not automatically inherit local tools.

## ChatGPT Work {#chatgpt-work}

[Prepare your folder](#prepare), then open **Settings › MCP servers › Add server** in the ChatGPT **desktop app**. Name the server `coscribe`, choose **STDIO** and set the command to `uvx`. Add these three arguments in order, one per field.

1. `coscribe-mcp@0.2.0`
2. `--root`
3. `C:/CoscribeDemo` (replace this with your folder)

Save and select **Restart**. Start a task on this computer. If you see **Chat** and **Work** options, select **Work**. Check that `build_deck` appears in the available tools before you [build the slide](#try-it). See the [OpenAI MCP guide](https://learn.chatgpt.com/docs/extend/mcp?surface=app) and [desktop app instructions](https://learn.chatgpt.com/docs/app).

## Dots {#dots}

Set up the [ChatGPT desktop app](#chatgpt-work) first. Under **Computers** in your dot’s profile, choose the computer you want to authorize. Ask your dot to start a local task there. Open that task, verify access to the tools and folder, then send the [street scene request](#try-it). See how [connected computers](https://learn.chatgpt.com/docs/dots/computers-and-apps) differ from cloud tasks.

## WorkBuddy {#workbuddy}

[Prepare your folder](#prepare). In the sidebar, open **Plugins (插件)**, then **MCP 服务器 › 配置 MCP**. For a new configuration, paste the following. If you already have servers, add only the `coscribe` entry under your existing `mcpServers`. Save and check the connection status. [WorkBuddy setup guide in Chinese](https://www.workbuddy.cn/docs/workbuddy/From-Beginner-to-Expert-Guide/Function-Description/MCP-Guide)

```json
{
  "mcpServers": {
    "coscribe": {
      "command": "uvx",
      "args": ["coscribe-mcp@0.2.0", "--root", "C:/CoscribeDemo"]
    }
  }
}
```

## Microsoft Copilot {#microsoft-copilot}

Download the street scene PPTX. If your Microsoft Copilot account accepts presentations, attach a copy you have permission to share and ask for feedback.

> Summarize the slide in one sentence and suggest two titles for a pitch to open a new store.

This example uses a shared file. Coscribe MCP creates the editable shapes on your computer. Features vary by plan and organization settings. See [file formats supported by Microsoft Copilot](https://support.microsoft.com/en-us/microsoft-365-copilot/file-formats-supported-by-microsoft-365-copilot).

## Try building a street scene {#try-it}

Download the SVG from the **Coscribe MCP** section on the homepage. Make a `slides` folder inside the shared folder and save the drawing there as `01.svg`. Ask your agent to list the files. When it sees the drawing, try this request.

> Use Coscribe MCP to turn the SVG in the slides folder into one editable PowerPoint slide. Save it as Night-Shift.pptx. Keep the original shape groups, check the exported deck and tell me what I should review by hand.

Open the file in PowerPoint. In the **Selection Pane**, select `Taxi` and move the entire cab. Expand `Pizzeria`, select a shape in the sign and change its fill color. The original SVG stays intact.

To start from scratch, ask an agent with file write access to draw an SVG and group the objects by scene element. Then use Coscribe MCP to export it. Review the result, since some SVG effects may not convert. If the connection fails, check that the agent can run `uvx` and access the folder. See the [server guide](https://github.com/OICWS/Coscribe/tree/main/office-agent/packages/coscribe-mcp#install-the-server) for more options.

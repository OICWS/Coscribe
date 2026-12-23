---
title: 用熟悉的办公助手做幻灯片
description: 选择你的助手，看看如何在本机接入 Coscribe MCP，或把已经做好的文件交给助手继续处理。
---

想试试首页的纽约街景？先下载 SVG 和 PPTX。可以直接打开 PPTX 编辑，也可以用本机助手从 SVG 重新做一份。

[Claude Cowork](#cowork)、[ChatGPT Work](#chatgpt-work) 和 [WorkBuddy](#workbuddy) 的桌面端提供本地工具设置。[Duet](#duet) 和 [Dots](#dots) 可以把任务交给已连接的助手。[Microsoft Copilot](#microsoft-copilot) 可用来审阅导出的文件。具体功能取决于客户端版本和账号权限。

## 准备一个文件夹 {#prepare}

1. 在电脑上安装 [uv](https://docs.astral.sh/uv/getting-started/installation/)，重新打开终端，运行 `uvx --version`。
2. 新建一个文件夹，例如 `C:/CoscribeDemo`，只放入你想交给助手的文件副本。
3. 把下面配置里的示例路径换成这个文件夹的实际路径。首次启动时，`uvx` 会联网获取 [Coscribe MCP 0.2.0](https://pypi.org/project/coscribe-mcp/0.2.0/) 及其依赖。

> [!NOTE]
> 文件夹限制只适用于 Coscribe MCP 提供的工具。助手本身可能有其他文件权限，也可能把读取的内容发给模型服务商。请先检查助手的权限和隐私设置。

## Claude Cowork {#cowork}

先[准备共享文件夹](#prepare)，再在 Claude 桌面版打开 **Settings › Developer › Edit Config**。如果菜单布局不同，可以直接打开 Windows 上的 `%APPDATA%\Claude\claude_desktop_config.json`。首次配置可粘贴以下内容。已有 `mcpServers` 时，只添加里面的 `coscribe` 条目。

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

保存后完全退出并重启 Claude。在本机的 Cowork 任务中，请助手列出共享文件夹里的文件，然后[试做街景幻灯片](#try-it)。参见 [Claude 桌面端的本地连接说明](https://support.claude.com/en/articles/15520349-use-claude-cowork-on-web-desktop-and-mobile)和[配置文件指南](https://modelcontextprotocol.io/docs/develop/connect-local-servers)。

## Duet {#duet}

[Claude Duet](https://support.claude.com/en/articles/17631495-get-started-with-claude-duet) 可以联系已有的 Cowork 任务。先在电脑上按 [Claude Cowork](#cowork) 的步骤配置，再让 Duet 把[街景请求](#try-it)转交给那个任务。回到桌面确认文件夹权限和生成结果。Duet 的云端电脑不会自动获得你的本地工具。

## ChatGPT Work {#chatgpt-work}

[准备好共享文件夹](#prepare)后，在 ChatGPT **桌面版**打开 **Settings › MCP servers › Add server**。名称填 `coscribe`，选择 **STDIO**。命令填 `uvx`，按顺序添加三个参数，每项单独填写。

1. `coscribe-mcp@0.2.0`
2. `--root`
3. `C:/CoscribeDemo`（换成你自己的文件夹）

保存后选择 **Restart**。在本机开始任务。如果界面区分 **Chat** 和 **Work**，选择 **Work**。确认工具列表中能看到 `build_deck`，再[试做幻灯片](#try-it)。参见 [OpenAI 桌面端接入指南](https://learn.chatgpt.com/docs/extend/mcp?surface=app)和[桌面应用说明](https://learn.chatgpt.com/docs/app)。

## Dots {#dots}

先在 [ChatGPT 桌面端](#chatgpt-work)接好工具。在 Dots 的 **Computers** 里确认你愿意授权的电脑，再让它在那台电脑上创建本地任务。打开任务，确认工具和文件夹可用，再发送[街景请求](#try-it)。[连接电脑的权限说明](https://learn.chatgpt.com/docs/dots/computers-and-apps)介绍了本地任务和云端任务的区别。

## WorkBuddy {#workbuddy}

先[准备共享文件夹](#prepare)。打开侧边栏的 **插件**，选择 **MCP 服务器 › 配置 MCP**。首次配置可使用下方内容。已有其他服务时，只把 `coscribe` 这一项加入现有的 `mcpServers`，保存后查看连接状态。[WorkBuddy 接入说明](https://www.workbuddy.cn/docs/workbuddy/From-Beginner-to-Expert-Guide/Function-Description/MCP-Guide)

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

下载街景 PPTX，用你有权分享的副本试一试。如果你的 Microsoft Copilot 账号支持上传演示文稿，附上文件并请它帮你审阅。

> 用一句话概括这页的主题，再给我两个适合开店提案的标题。

这个示例通过文件协作。生成可编辑图形的步骤仍由本机的 Coscribe MCP 完成。可用功能取决于你的版本和组织设置，详见[微软支持的文件格式](https://support.microsoft.com/zh-cn/microsoft-365-copilot/file-formats-supported-by-microsoft-365-copilot)。

## 试一试，组合一幅街景 {#try-it}

在官网的 **Coscribe MCP** 区域下载 SVG，在共享文件夹下新建 `slides` 文件夹，把图放进去并命名为 `01.svg`。先让助手列出文件，确认它能看到这幅图，再发送下面的请求。

> 用 Coscribe MCP 把 slides 文件夹里的 SVG 做成一页可编辑的 PowerPoint，另存为 Night-Shift.pptx。保留原来的图形分组，检查导出的文件，告诉我哪些地方还需要人工查看。

用 PowerPoint 打开文件，在 **选择窗格** 找到 `Taxi`，试着移动整辆车。再展开 `Pizzeria`，选中店招里的图形，调整填充颜色。原始 SVG 仍然保留。

想从头开始，也可以让有文件写入权限的助手先画 SVG，按场景分组，再交给 Coscribe MCP 导出。复杂效果可能无法转换，请检查成品。遇到连接问题，确认助手可以运行 `uvx`、访问所选文件夹，并参考[服务器指南](https://github.com/OICWS/Coscribe/tree/main/office-agent/packages/coscribe-mcp#install-the-server)。

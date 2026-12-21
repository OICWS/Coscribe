---
title: 连接邮箱和日历
description: 让 Coscribe 查邮件、安排会议或查工单。你可以只允许查看，让它在发送或修改前先问你。
---

如果只想查明天的空闲时间，先连接日历，再把新增或删除日程的操作设为需要批准。

## 连接一个服务 {#add-a-connector}

1. 打开 **Settings › Connectors › Discover**，找到要用的服务，点 **Connect**。
2. 如果浏览器打开登录页，在服务商自己的页面登录。Coscribe 看不到你的密码。
3. 回到 **Settings › Connectors**，在 **Yours** 中打开这个服务，检查连接状态。如果尚未连接，点 **Retry**。如果登录已过期，点 **Sign in**。

如果对话里已经出现连接卡片，直接点 **Connect** 即可。连接成功后，Coscribe 会继续刚才的任务。也可以先点 **Not now**，以后再到设置里连接。

看到 **Needs setup** 时，按提示在服务商那里注册应用。这个步骤通常只做一次。如果团队已经配置好了，点 **Copy a message for your admin**，把复制的消息发给管理员，索取设置文件。

## 选择哪些操作要先问你 {#choose-what-it-may-do}

在 **Yours** 中打开连接器。**Read-only tools** 列出查看信息的操作，**Write/delete tools** 列出写入或删除的操作。每项都可以单独设置。

| 选项 | 会怎样 |
|---|---|
| **Always allow** | Coscribe 直接使用，不问你。 |
| **Needs approval** | 每次都问你。见[审批](../use/approvals.md)。 |
| **Blocked** | Coscribe 不能使用。 |

如果对话中出现文件直链，可以让 Coscribe 保存原文件。下载会遵守工作区的网络设置。文件保存在工作区的 `downloads` 文件夹，也会显示在输入框上方。临时链接过期后，请让 Coscribe 再导出一次。

## 在工作流里使用连接器 {#use-a-connector-in-a-workflow}

连接器的工具可以作为[工作流](../workflows/workflows.md)的步骤，工作流也可以在连接器里出现新内容时启动。见[在事件发生时启动工作流](../workflows/workflows.md#start-on-an-event)。

## 列表里找不到服务怎么办？ {#add-a-custom-connector}

Coscribe 通过模型上下文协议（MCP）连接外部服务。如果服务商给了你 MCP 服务器地址或启动命令，请在 **Settings › Connectors** 中选 **Add › Add custom connector**，给连接器起个名字，再按你拿到的信息设置。

- **有网址**。在 **MCP server URL** 中填入地址，按服务商要求添加请求头。如果需要密钥，点 **Insert a secret**。请求头里只会出现 `{{secret:NAME}}`，实际值取自[密钥](../reference/settings.md#secrets)。
- **有启动命令**。选 **Run a local command instead**，填入命令（例如 `npx`）、参数和环境变量。

> [!WARNING]
> 本地命令以你的 Windows 账户权限运行。请只添加你信任的服务器。

## 只在一个文件夹里用的连接器 {#connectors-for-one-folder}

文件夹可以在 `.coscribe/mcp.json` 里带上自己的连接器。你接受这个文件夹的设置后，它们只在使用这个文件夹的对话里生效。见[文件夹自己的说明和规则](../workspaces/folder-settings.md)。

## 在其他应用里用 Coscribe 的工具 {#coscribe-mcp-server}

Windows 测试版内置的连接器客户端让 Coscribe 调用其他服务。要让其他应用使用 Coscribe 的工具，可以从 [PyPI 单独安装 Coscribe MCP 0.2.0](https://pypi.org/project/coscribe-mcp/0.2.0/)。Windows 便携包不包含这个服务器。安装 [uv](https://docs.astral.sh/uv/) 后运行：

```bash
uv tool install coscribe-mcp==0.2.0
```

然后按[配置指南](https://github.com/OICWS/Coscribe/tree/main/office-agent/packages/coscribe-mcp#install-the-server)把服务器接入其他应用。

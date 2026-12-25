---
title: 去哪里改设置
description: 按你想做的事，找到默认模型、文件夹权限、通知和后台运行等设置。
---

点右上角的齿轮打开 **Settings**。在桌面应用里也可以按 <kbd>Ctrl</kbd> + <kbd>,</kbd>。知道选项名称时，在顶部搜索框输入英文标签即可。

| 我想做什么 | 在哪里改 |
|---|---|
| 新对话默认用另一个模型 | **General › Default model** |
| 添加模型服务或启用一个模型 | **Providers** |
| 让 Coscribe 读取另一个文件夹 | **Workspaces › Allowed folders**，再到对应工作区选中它 |
| 关掉窗口后继续跑定时任务 | **General › Keep running in the background** |
| 只在任务失败或需要我处理时通知 | **General › Notifications › Problems only** |

## General · 外观、对话和通知 {#general}

| 设置 | 作用 |
|---|---|
| **Theme** | 浅色、深色，或跟随 Windows。 |
| **Interface font** | 为菜单、面板和对话选择 Figtree、Figtree 搭配简体中文字体、Segoe UI、系统字体或 OpenDyslexic。未安装 Segoe UI 时使用系统字体。 |
| **Motion** | **Reduced** 减少回答流式输出和其他地方的动画。 |
| **Conversation view** | **Simple** 只显示回答，不显示背后的步骤，加一行说明 Coscribe 正在做什么。**Detailed** 显示每一步。 |
| **What should Coscribe call you?** | 首页问候语里用的名字。 |
| **Default model** | 新对话使用的模型。每个对话都可以用自己的模型选择器切换。 |
| **Default mode** | 新对话开始时的[权限模式](../get-started/first-conversation.md#permission-modes)。 |
| **Global instructions** | Coscribe 应该一直知道的事。见[指令](../customize/instructions.md)。 |
| **Prompt suggestions** | 每次回答后显示下一条消息的建议。按 <kbd>Enter</kbd> 发送，按 <kbd>Tab</kbd> 编辑。生成建议会略微增加模型用量。 |
| **Background agents** | 让其他助手在后台同时处理任务，你可以继续聊天。可能明显增加模型用量。 |
| **Archive inactive conversations** | 对话 7、30 或 90 天没有动静后归档，或者从不归档。打开着或有工作在运行的对话永远不会被归档。 |
| **Keep running in the background** | 关掉窗口后 Coscribe 留在系统托盘里，定时任务照常运行。关掉这个选项，关窗口就会退出。 |
| **Notifications** | 选 **All** 接收每次任务运行的通知。选 **Problems only** 只在运行失败或需要你处理时接收通知。选 **Off** 关闭通知。 |
| **Draw attention when Coscribe needs you** | 回答完成或 Coscribe 在等你、而窗口不在前台时，让任务栏按钮闪烁。 |
| **Keep computer awake while Coscribe works** | 回答进行中不让电脑睡眠，好让长任务做完。显示器仍可关闭，合上笔记本盖子仍会睡眠。**Keep awake on battery power** 让它在用电池时也这样做。 |
| **Proxy** | 选 **System** 跟随系统设置，选 **No proxy** 关闭代理，或选 **Manual** 填写地址、直连主机、用户名和密码。 |

## Workspaces · 文件夹和权限 {#workspaces}

点 **New** 新建[工作区](../workspaces/workspaces.md)。要修改或删除已有工作区，打开名称旁的 **⋯** 菜单。

在 **Allowed folders** 中添加其他文件夹，设置读写权限。然后打开要使用这个文件夹的工作区，选中它。详见[允许访问其他文件夹](../workspaces/workspaces.md#allowed-folders)。

## Providers · 模型服务 {#providers}

在这里添加模型服务，选择要启用的模型。见[添加模型服务商](../get-started/providers.md)。

## Capabilities · 文件和工具 {#capabilities}

| 设置 | 作用 |
|---|---|
| **Create and edit files** | 允许 Coscribe 在工作区的文件夹里写和改文件。关掉后它只读文件，在对话里回答。 |
| **Artifacts** | 在对话旁边打开文档、演示、设计和仪表板。见[文档、设计和仪表板](../office/artifacts.md)。 |
| **Run scripts** | 允许 Coscribe 用 Python 或 Node.js 处理复杂任务。Windows 隔离检查失败时，脚本默认关闭。若选择不隔离运行，脚本就能使用你的 Windows 账户权限。见[脚本和隔离](../workspaces/workspaces.md#scripts-and-isolation)。 |
| **Run commands** | 允许用 cmd 或 PowerShell 执行命令，例如运行安装程序。检查 **Command sandbox** 和 **Private folders** 了解访问范围。未隔离的命令以你的账户权限运行。 |
| **Chats can hand tasks to Code** | 允许对话把编程工作交给编程助手 Codex。**Model for code** 选择它用的模型。**Change files without asking** 让它修改文件时不再逐个询问。 |
| **Python for scripts**、**Packages for scripts** | 用哪个 Python 运行脚本，以及脚本能用的额外 Python 和 Node.js 库。 |
| **LibreOffice**、**Codex** | 可选的下载，在这里安装、更新或删除。LibreOffice 用来生成页面预览。 |

## Secrets · 保存和使用密钥 {#secrets}

添加密钥或令牌后，只把它分给需要的工作区，并指定哪些网站能接收它。Coscribe 把密钥保存在 Windows 凭据管理器中，模型读到的消息、工具结果和日志里不会显示密钥值。

> [!IMPORTANT]
> 以你账户权限运行的程序仍可能自行读取凭据管理器。运行本地程序前，先确认来源可靠。

## Storage · 查看和清理空间 {#storage}

**Storage** 列出 Coscribe 在电脑上保存的内容、位置和占用空间。你自己文件夹里的文档不计入。打开页面时才开始统计，文件夹很大时需要等一会儿。

| 分组 | 可以做什么 |
|---|---|
| **Can be cleared** | 点 **Clear…** 删除没有用到的页面预览图、过长的脚本结果全文、临时文件或旧日志。对话里还在显示的预览图会保留。 |
| **In your folders** | **Uploaded files** 是你添加到对话的文件副本。点 **Choose files…** 查看每个文件用在哪些对话，再把不需要的移到回收站。 |
| **Can be removed and installed again**、**Managed elsewhere** | 点 **Manage** 打开对应的页面，在那里删除。 |
| **Needed by Coscribe** | 列在这里，方便你了解空间用在哪里。密钥文件只显示大小。 |

Coscribe 正在处理任务或等你答复时，不会清理。清理后无法恢复，移到回收站的文件除外。

## Skills、Connectors、Design systems {#skills-connectors-design-systems}

见[技能和插件](../customize/skills.md)、[连接器](../customize/connectors.md)和[设计系统](../customize/design-systems.md)。

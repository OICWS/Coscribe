---
title: 选择工作区和文件夹
description: 指定报告存在哪里、哪些文件夹只供读取，以及 Coscribe 可以访问哪些网站。
---

做月报时，可以把「月报草稿」设为主文件夹，把「销售原表」作为只读文件夹。这样，Coscribe 的文件工具可以在草稿文件夹里保存报告，读取数据时保留原表。

## 给这次对话选文件夹 {#pick-a-workspace-for-a-conversation}

1. 点输入框下方的工作区名称，选择现有工作区，或点 **New workspace**。
2. 新建时填写名称，在 **Folder** 选择保存报告的位置。新文件、截图和作品都放在这个主文件夹里。
3. 需要读取别处的原表时，按下方的[文件夹权限](#allowed-folders)说明添加来源文件夹，并检查权限是否为 **Read only**。

每个对话使用一个工作区。没有另选时使用 **Default**。**Sessions** 默认显示当前工作区的对话，切换到 **All workspaces** 可以跨工作区浏览或搜索。

## 调整工作区的访问范围 {#edit-a-workspace}

打开 **Settings › Workspaces**，在工作区的 **⋯** 菜单里选 **Edit**。也可以点 **New** 新建工作区。点开相应设置即可查看或调整。

| 设置 | 可以改什么 |
|---|---|
| **Allowed folders** | 主文件夹以外允许使用的文件夹。其他工作区要分别选择。 |
| **Sites** | 能打开哪些网站，以及[内置浏览器](../use/browser.md#allow-a-site)使用各网站时是否询问。 |
| **Secrets** | 允许在网络请求里使用哪些已保存的密钥。模型看不到密钥的值。 |
| **Scripts and commands** | 能否运行 Python 和 Node.js 脚本（**Scripts**）以及命令（**Commands**）。 |
| **Environment variables** | 传给脚本和命令的设置值。 |

在 **Sites** 选择合适的联网范围。

- **None** 关闭网页搜索、打开网页、下载和浏览器操作。隔离运行的脚本也不能联网。
- **Listed sites** 将网页访问、下载和浏览器操作限于列出的网站及其子域名。网页搜索仍然可用，隔离运行的脚本不能联网。
- **Any site** 允许访问任意网站。可以单独列出某个网站来设置浏览器权限。隔离运行的脚本还需开启 **Scripts may reach the internet too** 才能联网。

这些选项不代表整台电脑离线。使用云端模型时，服务商仍会收到请求里的消息、相关文件内容和工具结果。

## 给原表设置只读权限 {#allowed-folders}

在 **Settings › Workspaces › Manage** 的 **Allowed folders** 中管理共用列表。每个文件夹可以设为 **Read only**（只读）、**Read and write**（读写）或 **Read, write and delete**（读写和删除）。

回到当前工作区的 **Allowed folders**，点 **Use an allowed folder** 选中已有文件夹。点 **Add new folder…** 添加的新文件夹默认可读写。若只需读取原表，先在共用列表里改为 **Read only** 再使用。

从共用列表移除一个文件夹，所有选过它的工作区都会失去访问权。暂时找不到的文件夹会被标记，例如拔掉的移动硬盘，重新连接后可以继续用。

只想给本次对话访问权，可以等[文件夹申请卡片](../use/approvals.md#give-access-to-another-folder)出现后选 **Only this chat**。

## 确认脚本是否隔离运行 {#scripts-and-isolation}

Coscribe 会在 Windows 上检查脚本隔离是否可用。隔离运行的脚本只能使用当前对话的文件夹，不能删除或重命名其中的文件。要允许它联网，需选择 **Any site** 并开启 **Scripts may reach the internet too**。

> [!WARNING]
> 检查失败时，脚本默认关闭。如果在该工作区的 **Scripts and commands** 下开启 **Run scripts without isolation**，脚本将以你的 Windows 账户权限运行，能访问工作区以外的文件。请留意审批卡片上的 **Not isolated** 标记，先读脚本再批准。

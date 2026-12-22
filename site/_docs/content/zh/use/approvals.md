---
title: 决定哪些操作需要你确认
description: 分清只同意这一次、只给当前对话授权和长期允许。批准脚本前，先看它能访问哪些文件。
---

如果 Coscribe 想改销售原表，而你只要一份副本，在审批卡片出现时直接输入「请保留原表，把修改另存为新文件」。这样会拒绝当前操作，并告诉 Coscribe 怎样调整。

权限模式决定 Coscribe 何时询问你。文件夹权限可在[工作区](../workspaces/workspaces.md)查看，脚本是否隔离运行则看审批卡片。

## 选择何时询问 {#the-four-modes}

点输入框下方的模式按钮。想在改文件前先看一遍，选 **Manual**。想先看完整方案，选 **Plan**。

| 常用选项 | 会发生什么 |
|---|---|
| **Manual** | 修改文件、运行大多数命令前会询问。 |
| **Accept edits** | 可以直接修改和删除工作区文件。运行代码或对外操作仍可能需要批准。 |
| **Plan** | 先查阅资料，提交[计划](plans.md)等你确认，再开始修改。 |
| **Auto** | 审核模型判断哪些操作可以继续，拦下高风险操作，拿不准时仍可能问你。 |

回答进行中切换模式，要等这次回答结束才生效。新对话的默认选项在 **Settings › General › Default mode**。

> [!WARNING]
> 只有在 **Settings › General** 中开启 **Allow bypass permissions mode** 后，才会出现 **Bypass permissions**。选择它后，连有风险的命令也可能不经询问就执行。工作区的拦截规则仍有效。

## 回应审批卡片 {#approve-an-action}

卡片会列出要写入的文件、要执行的脚本或命令。先核对文件名和操作内容。找不到卡片时，点输入框上方的 **Show**。

- **Approve** 只同意这一次。
- **Deny** 拒绝。要说明原因，可以直接在输入框写下理由。
- **Allow for this task** 只出现在代码模块的命令和修改卡片上，允许这项任务后续的同类操作。
- 如果按钮写着 **Allow … in this chat**，允许的是本次对话中指定工具或程序的同类操作。只想批准当前操作时，选 **Approve**。

> [!IMPORTANT]
> Windows 上隔离运行的脚本只能使用当前对话的文件夹，不能删除或重命名其中的文件。只有工作区选择 **Any site** 并开启 **Scripts may reach the internet too**，隔离脚本才能联网。
>
> 如果卡片标有 **Not isolated**，脚本将以你的 Windows 账户权限运行，能访问工作区以外的文件。把鼠标移到标记上查看原因，先读脚本再决定是否批准。

## 允许访问另一个文件夹 {#give-access-to-another-folder}

如果只需要查一次上月的原表，在文件夹卡片上选 **Read only**（只读），再点 **Only this chat**。另外两个权限级别是 **Read and write**（读写）和 **Read, write and delete**（读写和删除）。

- **Allow** 把文件夹加入当前工作区和 **Allowed folders** 共用列表，以后仍可使用。
- **Only this chat** 只在本次对话中允许。
- **Save in my workspace instead** 在写文件时出现，改为保存到工作区。
- **Don’t allow** 拒绝访问。

这张卡片不会请求整个磁盘或你的用户主文件夹。

## 脚本提示需要安装软件包 {#install-a-package-for-a-script}

**Install a Python package** 或 **Install a Node.js package** 卡片会说明要安装什么、为什么需要。**Install** 安装到 Coscribe 自己的环境里。**Not now** 表示本次对话不安装。安装失败时，点 **Details** 查看安装记录。

## 回答普通问题 {#answer-a-question}

如果卡片问的是「用哪种版式」之类的问题，点选项或直接输入答案即可。

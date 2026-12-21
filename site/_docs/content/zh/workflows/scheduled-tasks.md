---
title: 定时整理日报和周报
description: 写一次要求，先试一次，再让 Coscribe 每周按时准备报告。每次的结果都可以单独查看。
---

想在周一开会前看到上周的销售简报？进入 **Scheduled › New task › Set up manually**，把任务命名为「周一销售简报」。在 **Instructions** 中写明要用的文件和想看到的结果。

> 从「每周销售」文件夹读取上周的销售表。按门店列出销售额和上周退款笔数。缺数据的地方标为「待核实」，保留原表。

## 创建任务 {#create-a-task}

1. 在 **Workspace** 选择能读取销售表的[工作区](../workspaces/workspaces.md)。**Model** 选 **Default model** 就会使用设置里的默认模型。
2. 先把 **Frequency** 设为 **Manual**，检查 **Permissions** 后保存。点 **Run now** 试一次。
3. 打开这次的报告，核对日期和金额。点铅笔图标编辑任务，把频率改成 **Weekly**，选择周一和开会前的时间，保存。

按文字说明创建的任务，每次执行时由模型决定具体步骤。想通过对话起草，可以在 **New task** 下选 **Create with Coscribe**，描述工作或带着它做一遍，再点卡片上的 **Review & save** 检查并保存。

如果每次都要按同一套步骤处理，选 **Build a workflow** 建立[工作流](workflows.md)。在对话完成工作后，**Save this job?** 卡片也可能提供 **Save as workflow**。只想把做法存成说明供下次参考，可选 **Save as skill**，详见[技能](../customize/skills.md)。

## 选择运行时间 {#choose-when-it-runs}

| **Frequency** | 什么时候运行 |
|---|---|
| **Manual** | 仅在你手动启动时 |
| **Hourly** | 每小时一次 |
| **Daily** 或 **Weekdays** | 每天或每周一至周五，在指定时间 |
| **Weekly** | 每周选定的一天和时间 |
| **Monthly** | 按选定的起始日期和时间每月运行 |

工作流还可以每隔几分钟启动，或在[收到新文件等事件发生时启动](workflows.md#start-on-an-event)。

## 哪些操作要等你批准 {#choose-what-it-may-do-without-you}

按文字说明运行的任务有自己的 **Permissions** 和 **Most steps**。后者是每次运行的步数上限。

| 设置 | 遇到需要批准的操作时 |
|---|---|
| **Ask before every action** | 暂停，等你批准。 |
| **Automatically approve** | 自动创建和编辑文件。运行代码或使用连接器前，由审核模型判断任务是否需要这项操作，未获批准的操作会跳过。 |
| **Never ask** | 不暂停询问，拦截规则仍然有效。只有在 **Settings › General** 开启 **Allow bypass permissions mode** 后才生效，否则按 **Automatically approve** 运行。 |

> [!WARNING]
> 选择 **Never ask** 后，任务可以不经询问就运行代码或使用连接器。只有在你确认任务指令可信时，才使用这个设置。

## 到点时保持应用运行 {#keep-the-app-running}

在 Windows 上，默认关闭窗口后 Coscribe 仍在系统托盘里运行，任务也会继续。托盘菜单里的 **Quit** 会退出应用。如果关闭 **Settings › General** 里的 **Keep running in the background**，关闭窗口就会退出应用。

应用退出期间错过的定时运行，会在下次启动时补跑一次。

## 看报告、处理暂停的任务 {#follow-the-runs}

打开 **Scheduled**，选择任务就能看到下次运行时间和最近记录。默认只显示当前工作区，选 **All workspaces** 可以查看其他工作区。用任务状态旁的开关暂停或恢复时间表，点铅笔图标修改名称或时间。

打开一条记录查看对话和报告。**Needs approval** 表示等你批准，**Waiting** 表示仍在等待。其他状态有 **Running**（运行中）、**Completed**（完成）、**Failed**（失败）和 **Stopped**（已停止）。

- 在 **Files › This run** 里查看记录到的输入、读取和生成的文件。这里链接到原文件，打开时按当前文件夹权限检查。
- 在 **Settings › General › Notifications** 选择每次结束都通知，或只在任务失败、需要你处理时通知。点击通知打开对应记录。

## 让下次接着做 {#remember-between-runs}

例如，只想跟进上周未解决的问题，可以在定时任务页面打开 **Remember between runs**。每次运行会给下次留下进度、停下的位置和变化。关闭后，下次运行不会带上这些笔记。

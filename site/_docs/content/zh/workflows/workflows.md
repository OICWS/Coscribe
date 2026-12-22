---
title: 把常做的事存成工作流
description: 以每月销售汇报为例，先保存可重复的步骤，再决定哪些地方请 AI 帮忙。
---

每个月都要做一份门店月报，哪些事能交给 Coscribe？你可以[自己决定哪几步需要 AI](#kinds-of-steps)。

- **表格格式一直没变**，按固定步骤算出各店的销售总额，全程可以不用 AI。
- **除了数字还想要一段总结**，照常算好总额，只请 AI 写摘要。
- **销售额突然下滑，想查原因**，告诉 AI 可以看哪些资料，让它自己查找差异，再把依据列出来。

## 保存步骤，先试一次 {#make-a-workflow}

先在对话里附上一份包含本月和上月数据的销售表，试着这样说。

> 请按门店汇总本月销售额，列出和上月差异最大的三家店。另存为一份月报，保留原表。

检查结果，点 **Save this job?** 卡片或 **Task details** 面板里的 **Save as workflow**，请 Coscribe 根据对话起草步骤。也可以输入 `/saveworkflow 门店月报`，名字可以省略。

1. 检查草稿里的输入文件、计算方法和保存位置，把 **Frequency** 设为 **Manual** 后保存。
2. 在 **Steps** 的 **Inputs** 下检查销售表是否已设为文件输入。如果没有，点 **Add an input** 添加文件输入，点 **Save inputs** 保存，再让读取销售表的步骤使用它。
3. 点 **Run now**，按提示选一份销售表副本。核对结果后再设为[定时运行](scheduled-tasks.md)。

想自己编排步骤，可从 **Scheduled › New task › Build a workflow** 开始。填写名称和运行时间，保存后再添加步骤。没有步骤时 **Run now** 不可用。

## 查看和调整工作流 {#the-workflow-page}

- **Overview** 显示运行时间、输入、访问范围和需要你确认的环节。点 **Show the flowchart** 可以看流程图。
- **Steps** 用来添加、修改或调整步骤顺序。也可以切到 **Flowchart** 看每一步的去向。
- **Runs** 可以打开以往的运行记录和报告。
- **Settings** 用来调整时间表、工作区和权限。已获允许的步骤会直接执行。需要你过目的地方，可以插入 **Approval** 让流程暂停。

## 哪几步需要 AI {#kinds-of-steps}

同一份月报可以有三种做法，也可以组合使用。

- **按固定步骤汇总。** 每月表格格式相同，用 **Tool** 读取销售表，用 **Script** 运行你审阅过的 Python 脚本来汇总，再用 **Check** 检查合计。这几步本身不需要模型判断。
- **只请 AI 写摘要。** 保留原来的计算步骤，接一个 **Model** 步骤，要求根据汇总结果返回「主要变化」和「待核实事项」两项。每次执行这一步调用一次模型。
- **请 AI 自己查找差异。** 如果每家店提交的材料不同，用 **Agent** 指定目标，例如「查明差异最大的门店有哪些退款记录」。选 **Within limits**，列出这一步可用的工具、文件夹和网站。需要你确认结论时，接一个 **Approval** 步骤。

在 **Steps** 里点 **Add a step** 时，还可以按需要选下面的步骤。

| 想做什么 | 选哪一步 |
|---|---|
| 请你补填月份，或等你确认后继续 | **Ask you** 收集后续要用的值，**Approval** 等你批准。 |
| 等待一份文件、一个时间点或一段时间 | **Wait** |
| 记住已经处理过的门店，供下次使用 | **Remember** |
| 运行另一项任务并使用结果 | **Run a task** |
| 按条件选两条路径之一，或从多条路径中选一条 | **If / otherwise** 或 **Choose a path** |
| 对每家店重复同样的步骤 | **For each** |
| 同时处理 2 到 6 组步骤，完成后再继续 | **At the same time** |

## 步骤出错时怎么办 {#autonomy}

支持重试的步骤可以设置重试次数。重试后仍失败时，可以选 **Stop the run** 停下、**Skip it and go on** 跳过，或 **Run other steps instead** 改走预先写好的备用步骤。

在 **Settings › If a step stops working** 里，选择 AI 能在多大范围内调整做法。选 **Match the steps**，Coscribe 会根据已保存的步骤自动选择所需的最低级别。

| 设置 | 允许的做法 |
|---|---|
| **Fixed** | 只执行保存的步骤。默认遇错会停下并通知你。已写进流程的 **Model** 步骤仍会调用模型。 |
| **Self-healing** | 网站改版导致浏览器步骤失败时，AI 可以尝试在新页面上完成这一步。 |
| **Proactive** | 允许 **Agent** 自行选择完成这一步的方法。某一步失败时，AI 可以补充步骤，新增的修改操作要等你同意。 |
| **Autonomous** | 允许 AI 自行安排整个任务的做法，仍受任务权限限制。 |

包含 **Agent** 的工作流至少需要 **Proactive**。如果该步骤选了 **Whole task**，则需要 **Autonomous**。不符合步骤要求的选项无法选择。Coscribe 解决网页变化后，可能会建议更新已保存的步骤，供你审阅。

## 收到新文件时自动开始 {#start-on-an-event}

想在销售表放进指定文件夹时启动月报，先确保工作流有文件输入。在 **Frequency** 选 **When a file arrives in a folder**，再选 **Folder to watch**。可以用 **File name pattern** 限定文件名。每个新文件各启动一次，并作为这次运行的输入。Coscribe 退出期间收到的文件会在下次启动时处理。

此外还有三种启动方式。

- **Every few minutes** 每隔几分钟运行一次。
- **When something new shows up in a connector** 每隔几分钟通过选好的连接器查询。首次检查会把已有条目标为已看过，以后每个新条目各启动一次。
- **When a program sends it an event** 允许同一台电脑上的程序带密钥向指定地址发送请求。点 **Wait for a sample** 可以用下一条请求来选择哪些内容填入工作流。这个地址只接收本机请求。

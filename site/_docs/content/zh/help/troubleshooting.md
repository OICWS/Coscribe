---
title: 没有回复或打不开文件怎么办？
description: 按遇到的问题找解决办法。也可以检查模型连接和本机设置，或导出一次失败记录。
---

如果还能打开对话，先看下面与你的情况相符的一项。需要检查本机设置时，输入 `/doctor`。**如果已配置默认模型，这项检查会向它发送一次简短的测试请求。**

## 常见问题 {#common-problems}

### 一直没收到回复 {#a-reply-fails-or-never-comes}

1. 打开 **设置 › AI 服务商**，检查模型名、服务地址和 API 密钥。用本地模型时，确认本地服务已启动。
2. 如果公司网络需要代理，在 **设置 › 常规 › 网络代理** 检查设置。不确定网络是否允许访问模型服务时，可以问公司 IT 人员。
3. 输入 `/doctor`，查看 **Model** 的结果。它检查的是默认模型。

### 打不开文件，或看不到刚做的修改 {#coscribe-cant-open-a-file-or-folder}

先在 Word、Excel 或 PowerPoint 中保存修改，再让 Coscribe 继续。它只能看到已保存的内容。发现文件有变化时，它会重新读取，再按新版本修改。

如果提示没有权限，请确认文件所在位置。Coscribe 的文件工具可以访问工作区和你允许的文件夹。确认是要用的文件夹后，在提示中授权，或[把它加进工作区](../use/approvals.md#give-access-to-another-folder)。

### 脚本无法运行 {#scripts-dont-run}

在 **设置 › 能力** 确认 **运行脚本** 已开启，再通过 `/doctor` 查看 **Python for scripts** 和 **Script isolation**。如果隔离检查失败，在工作区设置里重新检查。选择不隔离运行会让脚本获得你的 Windows 账户权限。

### 连接器断开了 {#a-connector-stops-working}

在 **设置 › 插件** 中打开对应的服务。未连接时点 **重试**，登录过期时点 **登录**。

### 定时任务没按时执行 {#a-scheduled-task-didnt-run}

确认任务没有暂停。Coscribe 需要在窗口或系统托盘中运行。想关掉窗口后继续执行任务，在 **设置 › 常规** 里打开 **关闭窗口后继续在后台运行**。如果任务到点时 Coscribe 已退出，下次启动会补跑一次。详见[定时任务](../workflows/scheduled-tasks.md)。

## 看懂检查结果 {#run-a-check}

在对话里输入 `/doctor` 后，检查卡会把问题排在前面。可以从卡片直接打开相应设置。

| 检查项 | 检查什么 |
|---|---|
| **Model** | 默认模型能否回答。如果不能，检查服务商的密钥、地址和模型名称，或者网络和[代理](../reference/settings.md#general)。 |
| **Python for scripts** | 有没有可以运行脚本的 Python。没有的话，在 **设置** › **能力** 里下载 Coscribe 自带的 Python。 |
| **Node.js for scripts** | 有没有安装 `node` 和 `npm`，用于 Node.js 脚本。需要的话从 [nodejs.org](https://nodejs.org) 安装。 |
| **Office conversion** | 有没有 Microsoft Office 或 LibreOffice 用来生成页面预览和转换文档。都没有的话，安装 Office，或在 **设置** › **能力** 里下载 LibreOffice。 |
| **Browser** | 有没有安装 Microsoft Edge 或 Google Chrome，用于浏览器面板和网页截图。 |
| **Script isolation** | 显示上次检查的结果。检查失败时脚本默认关闭。请到工作区设置重新检查。 |
| **Command sandbox** | 命令是否在沙箱中运行。未隔离的命令会以你的 Windows 账户权限运行。 |

## 需要报告问题时 {#report-a-problem}

在 [GitHub](https://github.com/OICWS/coscribe/issues/new) 说明你想做什么、实际发生了什么，以及 `/doctor` 的检查结果。不要贴出密钥或私人文件。

需要附上问题报告时，输入 `/doctor`，在检查卡上选择 **保存问题报告…**。也可以在 **设置 › 常规** 里选择，或在提示“页面无法显示”的页面上选择。报告包含 Coscribe 和 Windows 的版本、检查结果，以及 Coscribe 出错的位置，不包含密钥、密码、对话内容、文件名和报错原文。保存前可以看到文件的全部内容，也可以用自己的话补充发生了什么。文件不会自动发送。

如果 Coscribe 打不开，在提示无法启动的页面上选择 **保存问题报告…**。这份报告没有检查结果，也不能补充说明，只写明启动是怎样结束的，以及 Coscribe 出错的位置。

需要附上某次失败的记录时，在侧栏右键点对应的对话，选择 **导出失败记录…**。导出的文件包含模型、工具调用及失败情况、用量、耗时和每条工具错误的开头，不会自动附上对话正文。分享前先检查错误片段和自己填写的说明。文件由你保存，不会自动发送。

如果需要查看服务器日志，位置是 `%APPDATA%\Coscribe\logs\coscribe-server.log`。

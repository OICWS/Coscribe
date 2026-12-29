---
title: 文件和消息会发给谁？
description: 处理工作文件前，先确认谁能看到内容、哪些工具能联网、谁能修改文件。
---

要整理一份含客户姓名的表格？先看对话选用的模型，再看这次任务是否需要搜索网页、上传文件或调用外部服务。

## 哪些内容会发出去？ {#what-leaves-your-computer}

使用[本机上的模型](../get-started/providers.md#run-a-model-on-your-pc)时，模型请求留在本机。**搜索、浏览器、连接器和[能联网的脚本](../workspaces/workspaces.md#scripts-and-isolation)仍可能向外发送数据。** 分享工作文档前，先查看接收方的数据保留政策。

| 你让 Coscribe 做的事 | 谁会收到什么 |
|---|---|
| 用在线模型分析文件 | 模型服务商会收到消息、相关文件内容和工具结果。 |
| 搜索网页 | 搜索服务只会收到搜索词。直连 DeepSeek（每 1,000 次成功搜索 0.75 美元）或 Z.AI 国际站（每次搜索 0.01 美元）时，默认使用付费搜索。见[关闭方法](../get-started/providers.md#paid-search)。免费搜索引擎仍可能收到搜索词。 |
| 用[内置浏览器](../use/browser.md)访问网站 | 网站会收到网页请求。如果你让 Coscribe 上传文件，网站也会收到文件。 |
| 用[连接器](../customize/connectors.md)添加日程 | 日历服务会收到创建日程所需的信息。其他连接器发送的内容取决于具体操作。 |

在 **设置 › AI 服务商 › 网页搜索** 中关闭付费搜索只影响 `WebSearch`。读取网页时，`WebFetch` 仍可能使用[单独计费的 DeepSeek 备用接口](https://api-docs.deepseek.com/guides/fetch/)。

## 谁能修改文件？ {#what-keeps-actions-in-check}

- **文件工具**只能写入[工作区](../workspaces/workspaces.md)和你授予写入权限的文件夹。通过这些工具删除的文件会移到回收站。
- **脚本**通过 Windows 隔离检查后，访问范围限于工作区允许的文件夹。检查失败时，脚本默认关闭。如果选择[不隔离运行](../workspaces/workspaces.md#scripts-and-isolation)，脚本会使用你的 Windows 账户权限，可能访问其他文件。
- **浏览器**可以打开哪些网站，由工作区的[网站设置](../use/browser.md#allow-a-site)决定。

> [!IMPORTANT]
> [权限模式](../use/approvals.md)决定什么时候需要你批准。批准前，先看清要执行的操作。未隔离的脚本或命令能做你的 Windows 账户能做的事，即使只批准一次也有风险。

## 本机保存了哪些数据？ {#where-your-data-is-kept}

使用 Coscribe 本身无需注册账号。它在你的电脑上运行，没有自己的云端服务，也不会把使用记录发给开发者。

- 文件保存在原来的位置，Coscribe 可以直接在那里编辑。
- 对话、定时任务、技能和设置保存在 `%APPDATA%\Coscribe` 下。
- 通过设置保存的 API 密钥和[其他密钥](../reference/settings.md#secrets)存放在 Windows 凭据管理器里。
- 排查问题用的记录包括模型、工具调用、错误、用量和耗时，不含对话正文，也不会自动上传。

## 处理别人发来的材料时 {#things-to-watch-for}

邮件、网页和文档里可能藏着诱导模型执行其他操作的文字。Coscribe 会把这些内容当作材料处理，但模型也可能误判。处理陌生来源的内容时，慎用 **完全访问权限** 和 **帮我判断**。技能、插件和连接器也请只从可信来源添加。

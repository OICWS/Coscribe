---
title: 为文件夹保存常用说明
description: 把报告格式、文件命名等约定写一次。打开共享文件夹时，先检查随附的规则，再决定是否使用。
---

如果团队每月都用同一种格式交报告，可以在项目文件夹里的 `.coscribe/memory.md` 写下「金额以万元为单位，文件名用年月加门店名」。接受这些说明后，在该文件夹开始的新对话都会读到它们。

## 先检查文件夹带来的设置 {#accept-a-folders-settings}

打开 **任务详情**，找到 **Coscribe 对这个文件夹的了解**。对共享文件夹有写入权限的人都能改这些设置，Coscribe 会等你同意后才使用。

1. 查看列出的技能、连接器和提供给脚本的变量。
2. 留意 **直接运行**、**始终先询问** 和 **禁止运行**。
3. 认可这些设置后再点 **允许使用**。如果有人在 Coscribe 之外修改了这些文件，应用会再次询问。应用更新后，也可能对你之前接受过的文件夹再问一次。

新增或改过的内容要等你同意后才会使用。在此期间，你之前接受的 **始终先询问** 和 **禁止运行** 规则仍然有效。如果 `.coscribe/settings.json` 里的规则变了，或者文件被删掉，Coscribe 会提示你，并列出点 **确认** 后失效的规则。**允许使用** 和 **确认** 只接受卡片上显示的内容。如果点击前文件夹又有改动，卡片会显示现在的内容，请你再确认一次。

## 各项设置存在哪里 {#what-a-folder-can-hold}

| 文件 | 作用 |
|---|---|
| `.coscribe/memory.md` | 每次对话开始时读取的笔记，可以写文件夹的用途、惯例和名称。 |
| `.coscribe/skills/<name>/SKILL.md` | 只在这个文件夹里生效的[技能](../customize/skills.md)。Coscribe 核对 `skills` 里的前 500 个文件。有文件排在这之后的技能不会启用，**任务详情** 会列出是哪些。 |
| `.coscribe/settings.json` | 权限规则（`allow`、`ask`、`deny`）和传给脚本的设置值。 |
| `.coscribe/mcp.json` | 这个文件夹使用的[连接器](../customize/connectors.md)。 |

`memory.md`、`settings.json` 和 `mcp.json` 由你维护，Coscribe 不会自行写入，文件工具也不会移动或重命名 `.coscribe` 文件夹和工作区文件夹本身。对话附件保存在 `.coscribe/uploads/`。

## 规定哪些操作要先问你 {#permission-rules}

点输入框下方的工作区名称，再点当前工作区旁的齿轮。打开 **规则 › 添加规则**，选择文件操作、适用范围和是否询问。核对规则后点 **保存**，规则就会写入当前文件夹的 `.coscribe/settings.json`。所有使用这个文件夹的对话和工作流步骤都会从下一次匹配的操作起遵守这条规则。安全检查仍然有效。

也可以手动编辑这个文件，然后在 **任务详情** 点 **允许使用** 或 **确认**，让修改生效。下面的例子允许编辑 `reports` 里的文件，运行后台命令前询问，禁止删除文件和读取匹配的 `.env` 文件。

```json
{
  "permissions": {
    "allow": ["Edit(reports/**)"],
    "ask": ["RunCommandInBackground"],
    "deny": ["DeleteFile", "Read(**/*.env)"]
  },
  "env": {
    "REPORT_REGION": "East"
  }
}
```

这些规则影响原本需要批准的操作，以及读取文件。发生冲突时，`deny` 优先于 `ask`，`ask` 优先于 `allow`。请留意四项限制。

- `allow` 无法免除对外操作的询问，例如通过连接器发送消息。
- 单独一个 `*` 不能放行任何操作。
- `ask` 在 **帮我判断** 模式下也会询问。在工作流里，运行会停下来等你回答。
- 对 `Read` 设置的 `deny` 或 `ask` 适用于 Coscribe 自己的文件工具，包括读取、搜索、预览、复制、移动、转换和编辑，你上传的附件也一样。被 `deny` 拦住的图片附件不会发给模型，对话里会说明原因。脚本、命令和连接器不在内。如果也要拦住它们，请按名称禁止，例如 `RunPython`、`RunNode`、`RunScriptInBackground` 和 `RunCommandInBackground`。

规则写法沿用 Claude Code 的格式。可以填工具名、用 `*` 匹配名称，也可以在括号里限定主要参数，例如 `Write(docs/*)`。对 `MoveFile` 和 `CopyFile`，路径可以是来源，也可以是目标。路径可用 `./` 开头，也支持 `**`。`Read` 包括 `Grep` 和 `Glob`，`Edit` 包括 `Write` 和 `MultiEdit`。旧工具名如 `write_file` 仍然有效。

## 给脚本指定地区等信息 {#variables-for-scripts}

上例通过 `env` 把 `REPORT_REGION` 设为 `East`，这个文件夹里的脚本和命令都能读到。文件夹不能设置会改变所运行程序或网络去向的变量，例如 `PATH`、代理设置或 `PYTHONPATH`。

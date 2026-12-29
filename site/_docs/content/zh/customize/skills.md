---
title: 把常做的事存成技能
description: 保存写周报的方法，下次换一份数据也能沿用。还可以添加、停用或删除别人做的技能。
---

比如，你每周都先汇总订单，再列出异常，最后写一段摘要。做完一份满意的周报，就能把这套步骤存成技能。

## 保存这次的做法 {#save-a-job-as-a-skill}

在刚完成周报的对话里输入 `/create-skill weekly-report`。你也可以把 `weekly-report` 换成别的技能名。如果多步骤任务结束后出现 **Save this job?**，直接选 **Save as skill**。

想从头描述做法，打开 **设置 › 插件 › 查找并添加更多插件**，选择 **添加 › 用 Coscribe 创建**，在新对话里说明步骤。

打开 **设置 › 插件 › 筛选插件 › 我创建的**，就能找到本地独立技能，包括用上面两种方式创建的技能。Coscribe 从磁盘读取这些技能，编辑后或重启应用后仍能找到。

这里还会列出你手动添加的连接器。自己上传的技能或插件，可以在更多选项里选择 **标为我创建的**。删除项目会清除标记，重新上传到同一文件夹也要重新标记。桌面版将这些标记保存在应用偏好设置中，重启时即使端口改变也会保留。网页版的标记保存在当前浏览器配置中，仅用于当前站点和端口。

## 下次怎么用 {#use-a-skill}

在输入框里键入 <kbd>/</kbd>，从列表选中技能，再写这次的要求。比如“用这周的订单明细写周报”。也可以在斜杠后直接输入技能名。你的任务与技能描述相符时，Coscribe 也会自动选用合适的技能，包括内置技能。

## 添加别人做好的技能 {#add-skills-others-made}

打开 **设置 › 插件 › 查找并添加更多插件**。选择 **筛选插件 › 已验证**，查看 Coscribe 核对过仓库或服务地址的目录条目。这不代表对发布者的认可，也不保证插件安全。选择 **社区**，查看你添加的来源。两种情况下都要单独确认权限。再选一次同一项即可清除筛选。

- **从列表里挑**。点 **技能** 筛选包含技能的插件。插件市场收录了 [anthropics/skills](https://github.com/anthropics/skills) 和 [anthropics/knowledge-work-plugins](https://github.com/anthropics/knowledge-work-plugins) 的技能。先查看插件包含的技能、连接器和许可证，再点 **安装技能包**。同时包含技能和连接器的插件，在两个筛选里都能找到。点 **完成设置** 进入插件或服务详情，再决定是否连接。
- **已有文件**。点 **添加 › 上传插件或技能**，选择 `SKILL.md`、`.zip`、`.skill` 或 `.plugin` 文件。
- **从 GitHub 添加来源**。点 **添加 › 添加来源**，填写含有 `marketplace.json` 的公开仓库地址。在 **全部** 中打开外部插件，核对文件所在的仓库、固定的提交、许可证和文件内容。读不到插件时，列表会显示原因。Coscribe 不会执行安装命令。重新添加来源可以刷新已保存的列表。

> [!WARNING]
> Coscribe 会照着技能里的说明做事。只添加可信来源的技能。打开插件的 **文件** 页签可以阅读说明。

## 暂停使用或删除 {#turn-skills-on-or-off}

在 **设置 › 插件** 中选择 **技能**，打开要停用的技能并关掉开关。它的命令会从斜杠菜单中消失，重新启用前也无法执行。如果两个插件有同名命令，在 `/` 后输入开头几个字母，按插件名选择即可。

要删除已安装的插件，请打开它的菜单。**删除插件会一并删除其中的所有技能。**

如果想保留插件和技能，可以[只移除连接器](connectors.md#remove-a-connector)。以后技能需要使用该服务时，再重新添加连接器。

## 只在一个文件夹里用的技能 {#skills-for-one-folder}

把项目专用的技能放进项目文件夹里的 `.coscribe/skills/`。接受文件夹设置后，这些技能只在该项目的对话里生效。见[文件夹自己的说明和规则](../workspaces/folder-settings.md)。

## 手写一个技能 {#write-a-skill-by-hand}

技能是一个包含 `SKILL.md` 文件的文件夹。先写 `description` 和可选的 `name`，再用 Markdown 写出具体步骤。省略 `name` 时，Coscribe 使用文件夹名。单独上传文件时需要填写 `name`。

```markdown
---
name: Weekly report
description: Write the weekly sales report from the order export. Use when asked for the weekly report.
---

1. Read the latest export in Reports/Exports.
2. ...
```

描述决定 Coscribe 什么时候用这个技能，所以要写清楚它是做什么的、什么时候用。格式和 Claude Code 的技能相同。

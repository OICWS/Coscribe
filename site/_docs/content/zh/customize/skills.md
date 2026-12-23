---
title: 把常做的事存成技能
description: 保存写周报的方法，下次换一份数据也能沿用。还可以添加、停用或删除别人做的技能。
---

比如，你每周都先汇总订单，再列出异常，最后写一段摘要。做完一份满意的周报，就能把这套步骤存成技能。

## 保存这次的做法 {#save-a-job-as-a-skill}

在刚完成周报的对话里输入 `/create-skill weekly-report`。你也可以把 `weekly-report` 换成别的技能名。如果多步骤任务结束后出现 **Save this job?**，直接选 **Save as skill**。

想从头描述做法，打开 **Settings › Skills › Add › Create with Coscribe**，在新对话里说明步骤。

## 下次怎么用 {#use-a-skill}

在输入框里键入 <kbd>/</kbd>，从列表选中技能，再写这次的要求。比如“用这周的订单明细写周报”。也可以在斜杠后直接输入技能名。你的任务与技能描述相符时，Coscribe 也会自动选用合适的技能，包括内置技能。

## 添加别人做好的技能 {#add-skills-others-made}

打开 **Settings › Skills**，按来源选择添加方式。

- **从列表里挑**。点 **Discover**，查看来自 [github.com/anthropics/skills](https://github.com/anthropics/skills) 和 [github.com/anthropics/knowledge-work-plugins](https://github.com/anthropics/knowledge-work-plugins) 的开源技能。一个插件可以包含多个技能。先查看它包含的技能、使用的连接器和许可证，再点 **Add** 下载整组技能。
- **已有文件**。点 **Add › Upload a skill**，选择 `SKILL.md`、`.zip`、`.skill` 或 `.plugin` 文件。

> [!WARNING]
> Coscribe 会照着技能里的说明做事。只添加可信来源的技能，使用前在 **Yours** 中打开并阅读它的文件。

## 暂停使用或删除 {#turn-skills-on-or-off}

在 **Yours** 中关掉技能旁的开关，就能停用它，以后可以再打开。要删除，请打开技能旁的菜单。**删除插件中的一个技能，会一并删除这个插件的所有技能。**

## 只在一个文件夹里用的技能 {#skills-for-one-folder}

把项目专用的技能放进项目文件夹里的 `.coscribe/skills/`。接受文件夹设置后，这些技能只在该项目的对话里生效。见[文件夹自己的说明和规则](../workspaces/folder-settings.md)。

## 手写一个技能 {#write-a-skill-by-hand}

技能是一个包含 `SKILL.md` 文件的文件夹。文件开头是 `name` 和 `description`，再用 Markdown 写出具体步骤。

```markdown
---
name: Weekly report
description: Write the weekly sales report from the order export. Use when asked for the weekly report.
---

1. Read the latest export in Reports/Exports.
2. ...
```

描述决定 Coscribe 什么时候用这个技能，所以要写清楚它是做什么的、什么时候用。格式和 Claude Code 的技能相同。

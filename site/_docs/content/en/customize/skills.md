---
title: Save a task as a skill
description: Reuse the steps for a weekly report with fresh data. You can also add, disable or remove skills from others.
---

Suppose your weekly report starts with order totals, lists exceptions and ends with a short summary. Once you have a report you like, save that method as a skill.

## Save the steps you just used {#save-a-job-as-a-skill}

In the conversation where you finished the report, type `/create-skill weekly-report`. Choose your own name in place of `weekly-report`. If you see **Save this job?** after a multi-step task, you can also choose **Save as skill**.

To describe the steps from scratch, choose **Settings › Plugins › Add › Create with Coscribe** and explain the method in the conversation that opens.

## Use the skill next time {#use-a-skill}

Type <kbd>/</kbd> in the message box, choose the skill and add your request, such as “Write the weekly report using this week’s orders.” You can also type the skill’s name after the slash. Coscribe can pick a skill automatically, including a built-in one, when your request matches its description.

## Add a skill from someone else {#add-skills-others-made}

Open **Settings › Plugins** and choose how to add it.

- **Browse the list.** Open **Discover** for open-source skills from [github.com/anthropics/skills](https://github.com/anthropics/skills) and [github.com/anthropics/knowledge-work-plugins](https://github.com/anthropics/knowledge-work-plugins). A plugin can bundle several skills. Review the skills, connectors and license before choosing **Add** to download the whole set.
- **Use a file.** Choose **Add › Upload a plugin or skill** and select a `SKILL.md`, `.zip`, `.skill` or `.plugin` file.

> [!WARNING]
> Coscribe follows the instructions in a skill. Only add skills you trust and read the files under **Yours** before using them.

## Turn off or remove a skill {#turn-skills-on-or-off}

In **Yours**, use the switch next to a skill to turn it off. You can turn it back on later. To remove a skill, use the menu next to it. **Removing one skill from a plugin removes all the skills in that plugin.**

## Skills for one folder

A folder can bring its own skills in `.coscribe/skills/`. They apply only in conversations that use that folder, once you've accepted its settings. See [A folder's own notes and rules](../workspaces/folder-settings.md).

## Write a skill by hand

A skill is a folder with a `SKILL.md` file. The file starts with a `name` and a `description`, followed by the instructions in Markdown.

```markdown
---
name: Weekly report
description: Write the weekly sales report from the order export. Use when asked for the weekly report.
---

1. Read the latest export in Reports/Exports.
2. ...
```

The description decides when Coscribe uses the skill, so say what the skill is for and when to use it. This is the same format as Claude Code's skills.

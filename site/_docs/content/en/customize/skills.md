---
title: Save a task as a skill
description: Reuse the steps for a weekly report with fresh data. You can also add, disable or remove skills from others.
---

Suppose your weekly report starts with order totals, lists exceptions and ends with a short summary. Once you have a report you like, save that method as a skill.

## Save the steps you just used {#save-a-job-as-a-skill}

In the conversation where you finished the report, type `/create-skill weekly-report`. Choose your own name in place of `weekly-report`. If you see **Save this job?** after a multi-step task, you can also choose **Save as skill**.

To describe the steps from scratch, open **Settings › Plugins › Find and add more plugins**. Choose **Add › Create with Coscribe** and explain the method in the conversation that opens.

Open **Settings › Plugins › Filter plugins › Created by you** to find standalone skills saved locally, including skills you created either way above. Coscribe reads them from disk, so editing a skill or restarting the app keeps it in the list.

The list also includes connectors you added manually. To include a skill or plugin you uploaded, choose **Mark as mine** from its menu. Removing it clears the mark, even if you later upload it to the same folder. The desktop app saves these marks in its preferences across restarts and port changes. On the web, marks stay in the current browser profile for that site and port.

## Use the skill next time {#use-a-skill}

Type <kbd>/</kbd> in the message box, choose the skill and add your request, such as “Write the weekly report using this week’s orders.” You can also type the skill’s name after the slash. Coscribe can pick a skill automatically, including a built-in one, when your request matches its description.

## Add a skill from someone else {#add-skills-others-made}

Open **Settings › Plugins › Find and add more plugins**. The marketplace starts with **Your plugins**, followed by **Popular plugins**. Choose **Show all** beside a section to browse its full list. Use the back arrow after opening a plugin to return to your search results and position in the list.

Choose **Filter plugins › Verified** for catalog entries whose repository or service address Coscribe checked. This does not endorse the publisher or guarantee the plugin’s safety. Choose **Community** for sources you added. Either way, check the requested access yourself. Select the same filter again to clear it.

- **Browse the list.** Choose **Skills** to show plugins that include skills. The marketplace includes skills from [anthropics/skills](https://github.com/anthropics/skills) and [anthropics/knowledge-work-plugins](https://github.com/anthropics/knowledge-work-plugins). Review the skills, connectors and license before choosing **Add**. A plugin with both skills and a connector appears under both filters. **Finish setup** takes you to the plugin or service where you can choose whether to connect.
- **Use a file.** Choose **Add › Upload a plugin or skill** and select a `SKILL.md`, `.zip`, `.skill` or `.plugin` file.
- **Use a GitHub marketplace.** Choose **Add › Add a source** and enter the public repository that contains `marketplace.json`. Under **All**, open an external plugin to check its actual repository, pinned commit, license and files. If Coscribe cannot read the plugin, it shows the reason. It never runs installation commands. To refresh a saved list, add the source again. To stop showing it, choose **Add › Manage sources › Remove source**. Plugins you already installed stay in **Your plugins**.

> [!WARNING]
> Coscribe follows the instructions in a skill. Only add skills you trust. Open a plugin’s **Files** tab to read its instructions.

## Inspect the files {#inspect-plugin-files}

On a plugin’s **Overview**, expand a skill, command or agent to read its description. You can keep several items open. Choose a linked path to open that file. **Show all** reveals the rest of a long list. For a standalone skill, expand its row under **Skills** and choose `SKILL.md` to read its instructions.

For a connector in an installed package, use its arrow to check the available details. The copy button beside an address copies only what’s shown. Choose the connector’s name to open setup or manage an existing connection. Connecting a service needs separate approval. Viewing a command or agent does not run it.

Open **Files** to browse the version shown in the marketplace or the copy in **Your plugins**. A package opens its top-level `README.md` when available. A skill opens `SKILL.md`. Choose a file in the tree, then switch between **Preview** and **Source** for Markdown. The preview leaves out the header with the skill name and description. The source shows the whole file.

Use **Export as .zip** in **Files** to save the installed folder, including files you haven’t opened. The archive skips symbolic links, Python caches and Coscribe’s own source note. The marketplace preview only reads the listed version.

## Turn off or remove a skill {#turn-skills-on-or-off}

In **Settings › Plugins**, choose **Skills**. Expand **Included** to see built-in skills, or search by name. Choose **… › Turn off** beside a standalone skill to move it from **Active** to **Inactive**. Its command disappears from the slash menu and stops working until you turn it back on. If two plugins have the same command, type the first few letters after `/` and choose the one with the right plugin name.

To remove an installed plugin, use its menu. **Removing a plugin removes all its skills.**

To keep the plugin and its skills, you can [remove just the connector](connectors.md#remove-a-connector). To use that service in a skill again, add the connector back.

## Skills for one folder

A folder can bring its own skills in `.coscribe/skills/`. They apply only in conversations that use that folder, once you've accepted its settings. See [A folder's own notes and rules](../workspaces/folder-settings.md).

## Write a skill by hand

A skill is a folder with a `SKILL.md` file. Start with a `description` and an optional `name`, then write the instructions in Markdown. If you omit `name`, Coscribe uses the folder name. Include `name` when uploading a file by itself.

```markdown
---
name: Weekly report
description: Write the weekly sales report from the order export. Use when asked for the weekly report.
---

1. Read the latest export in Reports/Exports.
2. ...
```

The description decides when Coscribe uses the skill, so say what the skill is for and when to use it. This is the same format as Claude Code's skills.

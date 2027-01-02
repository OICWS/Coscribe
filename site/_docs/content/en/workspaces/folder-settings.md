---
title: Reuse instructions in a folder
description: Save report formats and file naming conventions once. Review the rules in a shared folder before accepting them.
---

If your team follows the same format every month, add a note to `.coscribe/memory.md` in the project folder. For example, “Show amounts in units of 10,000 yuan. Name each file with the year, month and store.” Once you accept the notes, Coscribe reads them at the start of each new conversation in that folder.

## Review the folder’s settings first {#accept-a-folders-settings}

Open **Task details** and find **What Coscribe knows about this folder**. Anyone who can write to a shared folder can change its settings. Coscribe waits for your agreement before using them.

1. Check the skills, connectors and variables supplied to scripts.
2. Review the actions listed under **Runs without asking**, **Always asks first** and **Never runs**.
3. Click **Use them** if you agree. If someone changes these files outside Coscribe, it asks again. An app update can also ask once more about a folder you accepted before.

Anything new or changed waits for your agreement. Meanwhile, the **Always asks first** and **Never runs** rules you accepted earlier still apply. If the rules in `.coscribe/settings.json` changed or the file was removed, Coscribe says so and lists the accepted rules that end when you click **Confirm**. **Use them** and **Confirm** accept only what the card shows. If the folder changes before you click, the card shows its current content and asks again.

## Find the files behind the settings {#what-a-folder-can-hold}

| File | What it does |
|---|---|
| `.coscribe/memory.md` | Notes on the folder’s purpose, conventions and names. Coscribe reads them at the start of each conversation. |
| `.coscribe/skills/<name>/SKILL.md` | [Skills](../customize/skills.md) that apply only in this folder. Coscribe checks the first 500 files in `skills`. It doesn’t use a skill with files past those, and **Task details** says which. |
| `.coscribe/settings.json` | Permission rules (`allow`, `ask`, `deny`) and environment variables for scripts. |
| `.coscribe/mcp.json` | [Connectors](../customize/connectors.md) this folder uses. |

You maintain `memory.md`, `settings.json` and `mcp.json`. Coscribe never writes to them on its own, and its file tools never move or rename the `.coscribe` folder or the workspace folder itself. Conversation attachments go in `.coscribe/uploads/`.

## Set rules for actions that need approval {#permission-rules}

Click the workspace name below the message box, then the gear beside the active workspace. Open **Rules › Add a rule**. Choose the file action, scope and when to ask. Check the exact rule and click **Save**. This writes to `.coscribe/settings.json` in the active folder. The next matching action in any conversation or workflow step using that folder follows the rule. Safety checks still apply.

You can also edit the file by hand, then click **Use them** or **Confirm** in **Task details** to accept the change. This example allows edits in `reports`, asks before background commands and blocks file deletion and reading matching `.env` files.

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

The rules affect actions that would otherwise need approval, and reading. If rules overlap, `deny` takes priority over `ask`, and `ask` over `allow`. Four limits apply.

- An `allow` rule cannot waive approval for an external action such as sending a message through a connector.
- A bare `*` allows nothing.
- An `ask` rule asks even in **Auto** mode. In a workflow, the run waits for your answer.
- A `deny` or `ask` rule on `Read` covers Coscribe’s own file tools: reading, searching, previewing, copying, moving, converting and editing, including files you attach. A picture you attach under a `deny` rule isn’t sent to the model, and the chat says so. Scripts, commands and connectors aren’t covered. To stop those too, deny them by name, for example `RunPython`, `RunNode`, `RunScriptInBackground` and `RunCommandInBackground`.

The format follows Claude Code’s settings. Use a tool name, match names with `*` or narrow the main argument in parentheses, as in `Write(docs/*)`. For `MoveFile` and `CopyFile`, the path can be the source or the destination. Paths may start with `./` and use `**`. `Read` covers `Grep` and `Glob`. `Edit` covers `Write` and `MultiEdit`. Earlier tool names such as `write_file` still work.

## Pass a region or other value to scripts {#variables-for-scripts}

The example sets `REPORT_REGION` to `East` under `env` for scripts and commands in this folder. A folder cannot set variables that change which programs run or where traffic goes, such as `PATH`, proxy settings or `PYTHONPATH`.

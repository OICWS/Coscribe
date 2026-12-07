---
title: A folder's own notes and rules
description: Let a folder tell Coscribe what it holds, which skills and connectors to use, and what may run without asking.
---

A folder can carry instructions for Coscribe in a `.coscribe` folder inside it. Coscribe reads them for any conversation that uses the folder, once you have accepted them.

## What a folder can hold

| File | What it does |
|---|---|
| `.coscribe/memory.md` | Notes Coscribe reads at the start of each conversation in this folder: what the folder is for, conventions, names. |
| `.coscribe/skills/<name>/SKILL.md` | [Skills](../customize/skills.md) that apply only in this folder. |
| `.coscribe/settings.json` | Permission rules (`allow`, `ask`, `deny`) and environment variables for scripts. |
| `.coscribe/mcp.json` | [Connectors](../customize/connectors.md) this folder uses. |

Coscribe itself never writes `memory.md`, `settings.json` or `mcp.json`; only you edit them. Attachments you send are kept in `.coscribe/uploads/`.

## Accept a folder's settings

Settings from a folder could come from anyone who could write to it, so Coscribe doesn't follow them until you agree. The **Task details** panel shows **What Coscribe knows about this folder**, listing the skills, connectors and rules the folder brings, grouped as **Runs without asking**, **Always asks** and **Never runs**, and any variables for scripts. Click **Use them** to accept.

If any of these files changes outside Coscribe, it asks again.

## Permission rules

`.coscribe/settings.json` uses the same shape as Claude Code's settings file:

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

A rule is a Coscribe tool name, a `*` pattern of names, or either with a pattern of its main argument in brackets, such as `Write(docs/*)`. As in Claude Code, `Read` also covers Grep and Glob, and `Edit` also covers Write and MultiEdit; a path pattern may start with `./` and use `**`. A rule that names a tool by its name before the rename to these ids, such as `write_file`, still works. The rules decide only actions that would otherwise wait for your approval. **deny** wins over **ask**, and **ask** over **allow**.

Some limits always hold:

- A rule never allows an action that leaves your computer, such as sending a message through a connector; those still ask.
- A bare `*` allows nothing.
- An `ask` rule asks even in **Auto** mode.

## Variables for scripts

The `env` values in `settings.json` are passed to scripts and commands in the folder. A folder can't set variables that change which programs run or where traffic goes, such as `PATH`, proxy settings or `PYTHONPATH`.

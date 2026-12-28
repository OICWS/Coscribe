# 0058: A plugin is a folder in the Claude and Codex format; the core is not a plugin

Status: proposed (2026-11-22, OICWS; the maintainer chose the Claude and Codex format in the
project thread). Adds to 0001, 0044 and 0046, which it does not change.

## Context
A skill and the connectors it works with are only combined in Discover's fixed bundles. Claude
and Codex converged on one format (checked 2026-11-22): a folder with an optional manifest,
`skills/<name>/SKILL.md`, an `.mcp.json` of servers, and a `marketplace.json` in a git repository
as a source; a folder holding only a `SKILL.md` loads as a one-skill plugin. DeepSeek Harness
makes the core itself plugins (npm code in-process, outside its sandbox, by its own SAFETY.md not
secure); Claude and Codex keep the host fixed.

## Decision

One organised folder is one plugin. People manage it in Settings › Plugins. The design
separates three layers.

| Layer | Responsibility |
| --- | --- |
| Distribution | Agent Plugins, Claude and Codex formats describe the folder and where to find its contents. |
| Components | A plugin can declare any combination of skills, commands, hooks, agents, local MCP servers and connectors. |
| Host | Coscribe owns model adapters, tool execution, permissions, approvals, the sandbox and stopping a run. |

The host decides which declarations it can run and which actions need approval. A folder
can describe more components than the current host supports.

- **A plugin is a folder.** Read a root `plugin.json` first. The recognised
  [Agent Plugins 1.1.0 schema](https://agent-plugins.org/specification) selects its fixed
  locations, including `skills/<name>/SKILL.md` and `mcp.json`. Other root manifests keep
  their existing paths. In the absence of a root manifest, try `.claude-plugin/plugin.json`
  then `.codex-plugin/plugin.json`. A lone `SKILL.md` remains installable.
- **A plugin skill has a qualified name** such as `legal:onboarding`. The short name works
  while unambiguous. Settings shows the qualifier on collisions. Both skills remain usable
  independently. An imported copy of a bundled plugin has a separate local qualifier,
  for example `local:pptx-pages:PPTX Pages`. The bundled copy keeps its switch and
  sole ownership of its tools. A development checkout can also carry a folder qualifier.
  If a single plugin repeats a skill name, include the relative folder in that key,
  for example `kit:skills:sales:onboarding`. Unique slash commands keep their spelling.
  Files, slash commands, switches and removal resolve the same owner.
- **Three sources of ability**: built-in tools, which only built-in plugins bring; a plugin's own
  scripts, run as any script is (0021, 0022, a missing package through 0057); and connectors.
- **Built-in plugins are installed by default** (Codex's installation policy, Claude's
  `defaultEnabled`). Coscribe's bundled skills become built-in plugins; a built-in plugin names
  the deferred tools it brings, and switched off, its skills are not offered and its tools are
  neither found nor run. The fixed tool list (0001) keeps its shape.
- **Browser is included** and always available. Its page explains site permissions (0050)
  and links to Workspaces. The preference for opening links in the built-in browser only
  controls where links open.
- **Settings › Plugins lists connectors and skills together.** A folder can declare a
  connector alone or alongside skills. Its page may show the connector's state and link to
  the matching configuration. A matching catalog URL leads to the catalog page. Other
  addresses and local commands may prefill setup for the user to confirm.
  Installing does not add a server, start a service, sign in
  or grant access. The existing connector login, tool policies and approval flow still apply.
  The model can still offer a connector during a conversation (0046).
- **Commands, agents and hooks are informational.** A package with just these components
  cannot be added. Settings explains that these components are unsupported.
- **Sources are git repositories with a marketplace.json.** A few curated sources come with
  Coscribe, pinned to a commit and checked by SHA-256 as Discover's catalog is; the person can
  add a source by its address or upload a `.zip`/`.plugin`, which no one has reviewed, and the
  page says so. The marketplace opens from Settings › Plugins.
- **The core is not a plugin**: the agent loop, approvals, the sandboxes, secrets and the folder
  rules stay in the code and cannot be replaced by an installed plugin.

## Consequences
- Claude and Codex plugins, a company's own repository and GitHub's open ones install as they are.
- A plugin's instructions and scripts are trusted as the person who installed it trusts them.
- A plugin's skills may name a script by `${CLAUDE_PLUGIN_ROOT}`; it is replaced by the folder.
- A plugin can be exported as a `.zip`. The export carries no connector grants.

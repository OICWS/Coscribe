# Install Coscribe plugins through Agent Plugins 1.1.0 (shipped)

Clients that look for a root `plugin.json` can now identify each plugin in
`plugins/`. The existing Claude and Codex manifests stay in place, as described
in [decision 0058](../decisions/0058-a-plugin-is-a-folder-in-the-claude-and-codex-format.md).

## Shipped

- Added root manifests for `dashboard`, `docx-editing`, `pptx-editing` and
  `pptx-pages`. All four retain version `0.1.0`.
- An offline test validates each plugin folder against the pinned 1.1.0 schema
  and checks its name and version against both client manifests.
- GitHub Copilot CLI 1.0.129 installed `dashboard` with one skill from the
  repository folder and from a copy containing only `plugin.json` and `skills/`.
  Each installation used a fresh profile. The installed manifest and skill
  matched the originals byte for byte.

## Not verified

- Windows installation and other clients. The installation checks ran on Linux
  without signing in or starting an MCP server.

## Follow-ups

- Copilot CLI warns that a future release will require marketplace installation.
  The local install results apply to the tested version.

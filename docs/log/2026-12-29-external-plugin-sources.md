# Install plugins hosted outside their GitHub marketplace (shipped)

[The official marketplace](https://github.com/anthropics/claude-plugins-official/blob/c9308d8f85c0dd11919e9c9620743e5246980241/.claude-plugin/marketplace.json)
listed 316 plugins. Settings showed 43, omitting 260 external packages, one command and
12 local entries with no supported components ([#2129](https://github.com/OICWS/Coscribe/issues/2129)).

## Shipped

- Settings › Plugins lists all 316 under **All**. A saved list from an older build can be
  refreshed by adding its source again. Opening an external entry reads only that package.
  The marketplace and its target have distinct pins. A missing SHA resolves once from the
  specified ref or the default branch. Preview and install use both pins and verify Git
  blob hashes. Failed reads keep the entry and its reason. Command sources never run.
- The existing loader and component rules in [0058](../decisions/0058-a-plugin-is-a-folder-in-the-claude-and-codex-format.md) still
  apply. Resolving a pin uses a launch-token-protected POST. GET requests leave the index
  unchanged. Installing a package does not configure, start or authorize a connector.
- In two empty profiles the running app previewed and installed the following packages.
  The skill paths matched the selected upstream folders. Reloading found all 16 names.
  Both upstream license files were checked against their Git blobs.

| Source | Pinned package | License | Files | Skills |
| --- | --- | --- | ---: | ---: |
| `url` | [Tavily](https://github.com/tavily-ai/skills/tree/778122e5f9c680f541eeceda5a5b36405eb7980c) | [MIT](https://github.com/tavily-ai/skills/blob/778122e5f9c680f541eeceda5a5b36405eb7980c/LICENSE) | 18 | 8 |
| `git-subdir` | [Airtable](https://github.com/Airtable/skills/tree/812ee67f1fd3d76fb45ff8df40afaa0448602ba8/plugins/airtable) | [MIT](https://github.com/Airtable/skills/blob/812ee67f1fd3d76fb45ff8df40afaa0448602ba8/LICENSE.md) | 26 | 8 |

[Chromium captures](screenshots/2129/) show the search before and after, the pinned
packages, Xcode's unsupported command, both installations and a 560 px window.
Airtable declared a connector. The server list stayed empty.

## Not verified

- Windows desktop rendering. The same Settings flow can be checked with Playwright on Windows.
- The other external packages were listed without installing them. No provider account,
  model call, plugin script or external MCP session was used.

## Follow-ups

None within #2129.

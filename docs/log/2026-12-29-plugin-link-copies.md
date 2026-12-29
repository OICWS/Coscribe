# Copy linked plugin files and load unnamed skills (shipped)

The [#2136 acceptance check](https://github.com/OICWS/Coscribe/pull/2136#issuecomment-8174080207)
found that internal links blocked installation and some listed skills disappeared on load.

## Shipped

GitHub plugin previews and installs use the same pinned tree. Each link is verified, then
its target files are copied as ordinary files and checked against their own Git hashes.
Missing targets, loops and paths leaving the plugin folder are rejected. A skill folder
supplies an omitted `name`. A description is still required.

I installed each package in an empty profile from the [pinned marketplace](https://github.com/anthropics/claude-plugins-official/blob/c9308d8f85c0dd11919e9c9620743e5246980241/.claude-plugin/marketplace.json).
All 124 package files matched their blobs. No symbolic links remained.

| Package | Files | Copies | Skills after reload |
| --- | ---: | ---: | ---: |
| [Supabase](https://github.com/supabase-community/supabase-plugin/tree/2c6d02d4565babe784103ee4d446a93ae9b24151) | 67 | 1 | 2 |
| [GrowthBook](https://github.com/growthbook/skills/tree/7a84f338fe217b20641cdc5c01b5b37f0b950527) | 47 | 4 | 4 |
| [Vanta](https://github.com/VantaInc/vanta-mcp-plugin/tree/345d86b55faa649e955b7ea5569cf52d8425c2d5) | 10 | 0 | 3 |

## Not verified

- Windows installation. The three installs ran on Linux.
- External account access. No plugin scripts ran and no provider accounts were connected.

## Follow-ups

None for these two changes.

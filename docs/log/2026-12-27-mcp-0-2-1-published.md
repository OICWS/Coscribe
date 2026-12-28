# Coscribe MCP 0.2.1 published to PyPI and the MCP Registry (shipped)

Why: `check_edit` in 0.2.0 could call an edit clean although it lost content
([prepared](2026-12-22-mcp-0-2-1-prepared.md)). The maintainer decided to release on 2026-12-27.

## Shipped
- PyPI: `coscribe-mcp` and its five engines at 0.2.1, wheels and source archives, from `5f0cb3f1`.
  This was the first release through the
  [`MCP release` workflow](https://github.com/OICWS/Coscribe/actions/runs/52123564753), without a token.
- MCP Registry: `io.github.OICWS/coscribe-mcp` 0.2.1, active and latest.
- The root README, the website, its guides in English and Chinese and the plan name 0.2.1.

## Checked
- The workflow installed the built packages by version on Linux and Windows before publishing.
- After it, a fresh install from PyPI on Linux passes the package's stdio check, and names the lost
  sheet protection, page header, Word title and added PDF attachment that 0.2.0 calls clean.

## Not verified
- An install from PyPI itself on Windows.
- GitHub's MCP directory listing (#1275).

## Follow-ups
- `check_edit` lists a PowerPoint text's changed formatting under `requested`, together with its
  words. Word and Excel name it apart.

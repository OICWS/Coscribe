# Coscribe MCP 0.2.0 published to PyPI and the MCP Registry (shipped)

Why: the first public release of the standalone Office MCP server (#1275). The
packages were published from Collins's PC; this records it in the repository.

## Shipped
- PyPI: `coscribe-mcp`, `coscribe-dashboard`, `coscribe-docx`, `coscribe-pdf`,
  `coscribe-pptx` and `coscribe-xlsx` at 0.2.0, wheels only. The five engine wheels
  are the `859ff1c3` release-candidate files; `coscribe-mcp` was built from #1766's
  head. Hashes and upload times are in the
  [release record](https://github.com/OICWS/Coscribe/issues/1275#issuecomment-7909954155).
- The account may create only four new PyPI projects per 24 hours, so two packages went
  up a day after the other four. Later releases of these projects are not limited.
- MCP Registry: `io.github.OICWS/coscribe-mcp` 0.2.0, active and latest.
- `coscribe-mcp`'s CHANGELOG dates 0.2.0; its README keeps a build from source only for
  unreleased changes.

## Not verified
- GitHub's MCP directory listing has not been checked.
- The public install was checked on Windows with Python 3.11 only.

## Follow-ups
- Check GitHub's MCP directory listing (#1275).

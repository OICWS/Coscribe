# The MCP Registry name matches the GitHub login's case (shipped)

Why: the MCP Registry checks a `io.github.<login>/` name against the GitHub
login case-sensitively, so `io.github.oicws/coscribe-mcp` would be refused for
the login `OICWS` (modelcontextprotocol/registry#689; its fix, PR #1788, is
still open). The name is baked into the wheel's README and PyPI files can't be
replaced, so it has to be right before 0.2.0 is published.

## Shipped
- `office-agent/packages/coscribe-mcp/server.json` and the README's `mcp-name`
  line use `io.github.OICWS/coscribe-mcp`.
- The README's install section no longer says the first release is planned.
- `tests/check_wheel.py` asserts the name starts with `io.github.OICWS/`.
- The five engine packages are unchanged.

## Not verified
- Publication to and discovery in the MCP Registry; the case rule was read from
  the Registry's source and issue, not tried against it.

## Follow-ups
- None.

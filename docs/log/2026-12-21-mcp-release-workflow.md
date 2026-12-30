# Coscribe MCP releases run from GitHub Actions with trusted publishing (shipped)

Why: 0.2.0 was uploaded by hand from the maintainer's PC with a PyPI token, and the Registry
step was run there too (#1275). Later releases should need only a version PR, one workflow
run and the maintainer's approval.

## Shipped
- `.github/workflows/mcp-release.yml` ("MCP release"), `workflow_dispatch` on `main` only:
  build six wheels and sdists, install `coscribe-mcp==<version>` from them on Linux and
  Windows, upload to PyPI through the `pypi` environment by trusted publishing (no token),
  then publish `server.json` to the MCP Registry with `mcp-publisher` 1.8.41 (SHA-256 pinned)
  over GitHub OIDC once PyPI serves the version.
- `office-agent/scripts/mcp_release_version.py`: the six versions, the exact engine pins,
  both `server.json` versions and a dated CHANGELOG heading must agree; with
  `--require-unpublished` PyPI must not have the version yet.
- `mcp-wheel.yml` reads the version from `server.json` instead of a hard-coded 0.2.0.
- Release steps and the maintainer's one-time setup (done 2026-12-21): `office-agent/packages/coscribe-mcp/RELEASING.md`,
  linked from the adapter README, root `AGENTS.md` and `docs/workflow.md`.
- `mcp_release_version.py` also checks the README's `mcp-name:` line, which the Registry
  reads from PyPI.

## Not verified
- No release has run through the workflow: trusted publishing, the `pypi` environment
  approval and the Registry's GitHub OIDC login are first exercised by the next release.

## Follow-ups
- Revoke the PyPI API token after the first release through the workflow succeeds
  (`RELEASING.md`).

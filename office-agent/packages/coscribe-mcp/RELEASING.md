# Releasing Coscribe MCP

The `MCP release` workflow (`.github/workflows/mcp-release.yml`) publishes `coscribe-mcp` and
its five engines to PyPI by trusted publishing, without a token, and then this folder's
`server.json` to the MCP Registry as `io.github.OICWS/coscribe-mcp`.

## One-time setup (maintainer)

Collins set this up on 2026-12-21:

- On PyPI, each of `coscribe-mcp`, `coscribe-dashboard`, `coscribe-docx`, `coscribe-pdf`,
  `coscribe-pptx` and `coscribe-xlsx` has a GitHub trusted publisher with owner `OICWS`,
  repository `Coscribe`, workflow `mcp-release.yml` and environment `pypi`. Only the PyPI
  account can see this list.
- On GitHub, the `pypi` environment has `OICWS` as required reviewer, deployment limited to
  `main`, and self-review not prevented, so the maintainer can approve a run they started.
- Keep the PyPI API token until the first release through the workflow has succeeded; then
  revoke it.

A new package (for example another engine) needs its own trusted publisher before its first
release. PyPI lets one account create at most four new projects in 24 hours (pypi/support#11978),
so a release that adds more than four packages has to be split. Releases of existing projects
are not limited.

## Each release

1. A version PR sets the new version in all six `pyproject.toml` files, in `coscribe-mcp`'s
   exact engine pins, in both `version` fields of `server.json`, and adds a dated
   `## <version>` heading to `CHANGELOG.md`. `office-agent/scripts/mcp_release_version.py` checks
   that they agree, and that the README's `mcp-name:` line names the manifest's server.
2. Merge it into `main`. The README's install commands name the published version until the
   maintainer decides to release: change them just before step 3, because the README becomes the
   PyPI page.
3. Actions → `MCP release` → Run workflow on `main`. It refuses a version that disagrees
   anywhere or that PyPI already has, builds the six wheels and sdists, and installs
   `coscribe-mcp==<version>` from them in a fresh environment on Linux and Windows.
4. Approve the `pypi` environment. The run uploads the six packages, waits until PyPI serves
   `coscribe-mcp`, then validates and publishes `server.json` to the Registry with a pinned
   `mcp-publisher`. The Registry name is case-sensitive: keep `io.github.OICWS/coscribe-mcp`, and
   the README's `mcp-name:` line, which the Registry reads from PyPI, must match it.

Re-running the failed jobs of that same run after a partial upload skips the files PyPI
already has; a new run refuses the version once `coscribe-mcp` is on PyPI. A rebuilt file
that differs from the uploaded one fails the upload, so a broken release takes a new version.

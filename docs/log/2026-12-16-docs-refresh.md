# The top-level docs catch up with the work merged on 12-13 to 12-16 (shipped)

Why: the recurring docs check found documents that no longer matched the code or the rules
after the PPTX and Dashboard engines, their plugins and the merge rule change landed.

## Shipped
- `README.md`: the PPTX Pages and Dashboard plugins install from this repository's marketplace,
  and `plugins/` is in the path table.
- `AGENTS.md`: `plugins/` is in the layout table.
- `ARCHITECTURE.md`: `coscribe-mcp` uses all three engines (it now builds decks with
  `coscribe-pptx` and exports Dashboards with `coscribe-dashboard`), and `plugins/` holds the
  guides.
- `SECURITY.md`: what the standalone MCP server reaches, that it writes only over local stdio,
  and that HTTP is loopback, read-only and token-gated (`coscribe_mcp/server.py`, `http.py`,
  `workspace.py`).
- `CONTRIBUTING.md`: the planner merges frontend PRs after the maintainer has looked at them
  (decision 0078); the full area list that the `PR text` check accepts (`scripts/pr_format.py`);
  the `E2E` Playwright check on UI and server changes (`.github/workflows/e2e.yml`).
- `office-agent/PPTX_DESIGN.md`: the vendored formula compiler now lives in `coscribe-pptx`.

## Not verified
- Nothing to run: documentation only.

## Follow-ups
- `.gitleaks.toml` still allowlists `src/coscribe/tools/_native_animation_presets/animation_presets.json`,
  which moved to `packages/coscribe-pptx/src/coscribe_pptx/_native_animation_presets/` (#1414).
- `components.toml` gives `plugins/`, `.claude-plugin/` and `.agents/plugins/` no owner, so
  `slice.py` finds no card for them.

# Select tests for changes to shared Python packages (shipped)

Why: CI could not trace an edit in an engine back to the tests of the app using it.
For example, changing PowerPoint dash styles ran the full app suite.

## Shipped
- `office-agent/scripts/ci_scope.py` follows imports into the workspace packages, including
  re-exports, data files and the MCP server launched with `python -m coscribe_mcp.server`.
  The wheel workflow still runs each distribution's own tests.
- `office-agent/scripts/selection_audit.py` can sample workspace modules and reports the scope
  alongside the number of test files selected. A change to `coscribe_pptx/dashes.py` selects
  the deck tests and leaves out the Excel golden tests.

## Not verified
- The effect on Windows run time.

## Follow-ups
- Require a clean review for every code PR as tracked in `docs/plan.md`.

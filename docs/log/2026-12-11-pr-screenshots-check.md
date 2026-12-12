# A frontend PR must show screenshots, and the PR text check enforces it (shipped)

Why: the maintainer's rule (2026-12-11) is that a PR changing the frontend shows screenshots of
the change. It should not depend on anyone remembering.

## Shipped
- `.github/PULL_REQUEST_TEMPLATE.md`: `## Screenshots` says when it is required and what to show
  (before and after, light and dark where colours changed), and the one-line escape
  `Screenshots: none (<why>)`.
- `office-agent/scripts/screenshots.py` and a `Screenshots for a frontend change` step in
  `pr-text.yml`: when the diff touches `office-agent/frontend/src/` outside test files, the
  description (read after `strip_footer.py`) needs an image under `## Screenshots` or the `none`
  line. HTML comments are ignored, so the untouched template never passes.
- `tests/test_screenshots.py`; the rule is named in `office-agent/CLAUDE.md`, `CONTRIBUTING.md`
  and `docs/start-guide.md`.

## Not verified
- The step on GitHub itself is shown only by this PR's own checks (see its description).
- Desktop app UI changes (`office-agent-desktop/`) are named in the template but not checked by
  the script; the issue scoped the check to `frontend/src/`.

## Follow-ups
- Extend the check to `office-agent-desktop/` UI files if the maintainer wants it enforced there.

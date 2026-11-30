# The top-level docs catch up with the work merged on 11-26 to 11-28 (shipped)

Why: the recurring docs check. The living documents were checked against what merged after #1081
(Word and Excel previews, unified file previews, approval reasons, Auto mode reviewing commands and
Bypass mode, custom provider formats and the provider test, web search failing fast with the
provider's search as fallback, the public benchmark runner and its fixes, mutation runs on pull
requests).

## Shipped
- `README.md`: Bypass mode and "allow similar calls" on a card; Word, Excel and slide previews
  beside the conversation; Responses and Azure OpenAI for custom providers, and the one-click
  provider test.
- `ARCHITECTURE.md`: Bypass mode, the floor every mode keeps and the similar-call allowance
  (decision 0062); the Excel preview read by the server without an office program; web search
  asking the free engines at once and falling back to the provider's own search.
- `CONTRIBUTING.md`: the `Mutation of the changes` check reports survivors to answer.
- `office-agent/evals/README.md`: SpreadsheetBench's checker needs numpy; a checker that cannot
  run leaves the task ungraded.

## Not verified
- Nothing to run; wording checked against `conversation/turn_text.py`,
  `conversation/approvals.py`, `web/schemas.py`, `web/routes/settings/provider_checks.py`,
  `web/spreadsheet_preview.py`, `tools/web/_search.py`, `evals/external.py` and
  `.github/workflows/mutation-changes.yml`.

## Follow-ups
- `docs/plan.md`, `SECURITY.md` and `office-agent/README.md` were not checked: open PRs #1128,
  #1136, #1137 and #1138 change them.

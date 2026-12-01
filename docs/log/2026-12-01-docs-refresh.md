# The top-level docs catch up with the work merged on 11-29 to 12-01 (shipped)

Why: the recurring docs check. The living documents were checked against what merged after #1139
(changing an existing PDF, Excel check boxes and pie of pie charts, joining Word tables,
`measure_picture` and native shapes for redrawn slides, the DSML tool-call repair, the per-tool
schema snapshot, evals on OpenCode Go and one process per benchmark task).

## Shipped
- `README.md`: an existing PDF can be changed (pages in, out and moved, page numbers redone,
  properties kept).
- `ARCHITECTURE.md`: about 130 built-in tools (133 in `tests/tool_schemas/`), not about 100;
  `pypdf` among the office libraries.
- `office-agent/evals/README.md`: each public-benchmark task runs in a process of its own,
  `--jobs` at a time, and a task whose process dies is an error row.

## Not verified
- Nothing to run; wording checked against `tools/office/pdf/tools.py`, `pyproject.toml`,
  `tests/tool_schemas/` and `evals/external.py`.

## Follow-ups
- `docs/plan.md` and `office-agent/README.md` were not checked: open PRs #1179 and #1180 change
  them.

# Office scores on every dev task of the three public benchmarks (shipped)

Why: the README showed OfficeVal on 24 of 34 dev tasks and DocOps on 40 of 106, both measured
without scripts, so the maintainer asked for full dev runs to replace them.

## Shipped
- `docs/scores/scores.toml`, the redrawn cards, the README badges and table, and
  `docs/scores/README.md`: OfficeVal 0.69 mean on all 34 dev tasks, SpreadsheetBench Verified
  88 of 100, DocOps 66 of 106. Product code `aa0a362`, `opencode:deepseek-v4.1-flash`, effort
  `low`, scripts available, one attempt per task; reruns only for connection errors and tasks cut
  off when a run was split.
- On the earlier samples: OfficeVal's 24 tasks 0.66 → 0.78, DocOps's 30-task sample 13 → 15.

## Not verified
- The held-out halves; no version is frozen.
- The six OfficeVal tasks whose checker needs Word on Windows are outside the 34 dev tasks.
- Run-to-run variance: single OfficeVal tasks swing by up to 0.7 between runs, and each task ran
  once.

## Follow-ups
- The failure analysis behind the next fixes is a comment on the plan issue (#1341).

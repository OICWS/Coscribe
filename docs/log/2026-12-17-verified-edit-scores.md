# Score collateral Office edits with the save checks (shipped)

An edit could pass its content checks and change an unrelated column width without
lowering the preservation score.

## Shipped
- The offline scorer uses the Excel, PowerPoint and Word comparison fields from
  [decision 0084](../decisions/0084-verified-office-edits.md). Each task declares its scope
  on the original. The scorer records protected fields that differ in the output.
- Fidelity summaries count collateral changes and flag wrong files returned by successful
  runs. The [scoring rules](../../office-agent/evals/README.md#preservation-on-edits) explain
  the denominator and how to recheck saved runs without a model.

## Not verified
- No paid evaluation or public benchmark run.

## Follow-ups
- #1510 covers real-file tasks and reporting benchmark results.

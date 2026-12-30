# [evals] Score preservation and report equivalent cost on Office edits (#1510)

## Shipped

Compare the original Office inputs with the submitted outputs separately from task correctness. Count retained units outside declared changes for four Word, five Excel and three PowerPoint tasks. Record changed units in checks.json and show retention beside model calls, tokens and cost in summary.json. OpenCode Go uses the equivalent direct Flash price for comparison. No product or model changes.

## Checked

Six offline controls passed. All twelve originals scored 1 against themselves. A permitted edit in each format kept the score at 1. A changed Word run, formula on another sheet and moved shape lowered it. A single changed custom XML byte was detected. Checked cached token pricing and the unknown-model fallback.

## Not verified

The planner owns the live run. Structural changes such as splitting runs or renaming package parts can score differently even if rendering is unchanged. Go pricing is an estimate, not the subscription charge.

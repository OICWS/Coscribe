# Office benchmark scores

The scores on the [README](../../README.md), where each comes from, and how much it covers. All
runs use DeepSeek V4.1 Flash with reasoning effort `low`, through `office-agent/evals/external.py`
(OfficeVal, SpreadsheetBench) or `office-agent/evals/external_docops.py` (DocOps), and each task
is graded by the benchmark's own checker. How to run them, and what a run costs:
[`office-agent/evals/README.md`](../../office-agent/evals/README.md).

**Script availability (#1517).** Scores before 2026-12-20 were measured without
script execution. The unattended reviewer refused `RunPython` and `RunNode` when it
needed a person. Runs since preapprove those two tools in a disposable container; each
row says which it had. The product keeps its own approval and isolation rules.

Every score here is on **dev tasks**: the half of each benchmark we look at while fixing things
(`office-agent/evals/external_splits.json`). A dev score can rise from tuning to those very
tasks. The held-out half runs once, when a version is frozen, and is reported beside it.

| Benchmark | Score | Sample | Date | Record |
|---|---|---|---|---|
| OmegaUse OfficeVal | 0.69 mean completion | all 34 dev tasks, scripts available | 2026-12-20 | [below](#all-dev-tasks-2026-12-20) |
| SpreadsheetBench Verified | 88 of 100 correct | 100 dev tasks, the first attempt at each, all graded, scripts available | 2026-12-20 | [below](#all-dev-tasks-2026-12-20) |
| DocOps | 66 of 106 pass | all 106 dev tasks, scripts available; a task passes only when every check passes | 2026-12-20 | [below](#all-dev-tasks-2026-12-20) |
| OmegaUse OfficeVal | 0.66 mean completion | earlier: 24 of 34 dev tasks, no scripts; 23 from one run, 097 rerun after its fix; 9 picture-to-slide tasks and 032 left out | 2026-12-02 | [below](#officeval-24-dev-tasks-2026-12-02) |
| OmegaUse OfficeVal | 0.48 mean completion | all 93 tasks that could be graded off Windows, on the code of that day | 2026-11-25 | [log](../log/2026-11-25-external-benchmarks.md) |
| SpreadsheetBench Verified | 85 of 100 correct | earlier: 100 dev tasks, no scripts, the first attempt at each; about 90 with reruns after two fixes | 2026-11-28 | [log](../log/2026-11-28-spreadsheetbench-all-dev.md) |
| DocOps | 21 of 40 pass | earlier: 40 of 106 dev tasks, no scripts: the 10-task trial and a 30-task sample; a task passes only when every check passes | 2026-12-03 | [log](../log/2026-12-03-docops-sample.md) |

The README's card is drawn from [`scores.toml`](scores.toml) by
`office-agent/scripts/score_card.py`; change the numbers there, redraw, and update the badges
and this table in the same pull request.

## All dev tasks, 2026-12-20

Model `opencode:deepseek-v4.1-flash`, reasoning effort `low`, product code at `aa0a362`, with
`RunPython` and `RunNode` available (#1517). One attempt per task; a task that ended on a
connection error, or was cut off when the run was split across processes, was run again and the
rerun is the counted row (OfficeVal 051, 053, 057; DocOps l4_054, pdfwf_002). Checkers: OfficeVal
`022e02f` with the Hugging Face dataset at `0d830b5`, DocOps `ccf7a75`, SpreadsheetBench `49b73a9`.

| Benchmark | Score | Breakdown |
|---|---|---|
| OfficeVal, 34 tasks | mean 0.690 | the 24 tasks of the 2026-12-02 record: 0.781 (was 0.659); the 9 picture-to-slide tasks: 0.525; 032: 0, timed out at 30 minutes without the PDF it asks for |
| SpreadsheetBench, 100 tasks | 88 pass | 7 of the 12 failures are sheet-level tasks written as a request for a macro |
| DocOps, 106 tasks | 66 pass | atomic 23/26, composite 18/20, single-document workflow 8/10, cross-document 5/10, level 3 10/20, level 4 2/20 |

DocOps level 4 checks open sheets and headings by names the instruction and its inputs never give
(the grant task's checks want a `Budget Summary` sheet; the instruction and inputs name none), so
its 2 of 20 says little about the agent. On the 30-task sample of 2026-12-03, 15 pass (13 then).

## OfficeVal, 24 dev tasks, 2026-12-02

Model `opencode:deepseek-v4.1-flash`, code at `f5eed24` (before #1204). Score is the task's
completion fraction from OfficeVal's verifier.

| Task | Score | Task | Score | Task | Score |
|---|---|---|---|---|---|
| 003 | 0.57 | 044 | 0.79 | 086 | 0.93 |
| 011 | 1.00 | 045 | 0.45 | 089 | 1.00 |
| 012 | 0.84 ¹ | 049 | 0.81 | 090 | 1.00 |
| 016 | 0.60 | 059 | 0.00 | 091 | 0.00 |
| 017 | 0.28 | 060 | 0.68 | 092 | 0.90 |
| 022 | 0.00 | 069 | 0.21 | 096 | 0.98 |
| 033 | 1.00 | 070 | 0.81 | 097 | 0.10 → 0.89 ² |
| 034 | 0.42 | 082 | 0.75 | 098 | 0.96 |

Mean 0.627 as run; 0.659 with 097's rerun (both from the unrounded scores).

1. The run ended with a connection error partway and was graded on what it had written.
2. Rerun alone after #1204 (charts over numbers written as text), code at `d08d87e`:
   55 of 62 checks. The other 23 tasks were not rerun.

Left out, 10 of the 34 dev tasks: 046, 051, 052, 053, 055, 056, 057, 072 and 073 redraw a picture
as a slide and were being worked on separately; 032 was left out at the maintainer's request.
Six of those picture tasks averaged 0.58 when last measured together
([log](../log/2026-11-27-redraw-picture-slides.md)), so the full dev set's mean would be lower.

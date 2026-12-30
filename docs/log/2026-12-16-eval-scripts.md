# Office evals can run scripts in a disposable container (shipped)

The scheduled tier fell from skip to auto with bypass disabled. On Linux, the reviewer
referred scripts to a person and the unattended client refused them (#1517).

## Shipped

The Office harness keeps auto mode and preapproves only RunPython and RunNode.
The scripted-user suite clears both exceptions. Product settings are unchanged.
The new regression reproduced the refusal on main. The external, provider and
scripted-user test files passed (48 tests).

On Linux, the first 20 SpreadsheetBench Verified dev IDs in external_splits.json ran
through OpenCode Go DeepSeek V4.1 Flash at low effort in a disposable container.
The first task ran separately, then the other 19. All 20 produced a result.
The audit logs show 221 Python approvals and zero refusals. The task records show
221 Python calls, including 14 tool errors. No benchmark task chose Node. A separate
Node smoke test in the container returned 42 with exit code 0.

The checker passed 18 of 20 (45738 and 54667 missed). Seven LibreOffice processes
were killed during grading under memory pressure. Those seven scores use the same
saved outputs graded individually, with no new model calls. The runner recorded 378
model calls (18.9 per task) and $0.6262 equivalent off-peak cost ($0.0313 per task).
Task 38537 alone accounts for $0.3524 of that estimate. These figures use reported
token counts, not a subscription invoice.

## Not verified

No held-out run or comparison of model quality. Existing Linux scores predate script access.

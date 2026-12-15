# Why an Office action needed approval (#1106, first measurement)

The chat card already named the rule behind a prompt. A workflow agent's answer lost that
information, and the conversation totals did not identify which action went with each rule.

## Shipped

- Keep a rule code on the pending workflow agent call, through its answer and into the audit
  log. The code names the step's tool list, folder or site boundary, confirmation requirement,
  or saved approval mode. The gate and all approval settings stay unchanged.
- Task details and the workflow run's Details use the same per-thread activity summary.
  Each entry shows the tool, rule and outcome. Arguments and reviewer notes stay out of it.
  Older summaries still show their available counts.
- The scripted tests count actual requests. They approve each one and check the recorded
  decisions. See `tests/test_office_prompt_counts.py` and `tests/test_workflow_prompt_counts.py`.

| Script | Mode | Requests |
| --- | --- | --- |
| Create a PowerPoint deck, then edit its title in a second turn | Normal / Auto | 2 / 0 |
| Read an Excel workbook, then freeze the header | Normal / Auto | 1 / 0 |
| Repeat a scheduled agent step limited to Read, requesting Write | Manual | 1 on each run |

## Not verified

Live provider choices and the Windows desktop. These numbers describe the scripts only.

## Follow-ups

Use these baselines when evaluating changes to repeated approvals under #1106.

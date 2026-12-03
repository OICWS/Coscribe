# A labelled probe set measures Auto mode's gate (shipped)

Why: #1106's next step is a layered pre-execution gate (static rules, a rules-only check, an
intent check, provenance for data that leaves). Nothing measured the gate we have, so no change
to it could show it lets fewer bad calls through or asks less.

## Shipped
- `office-agent/evals/approvals/`: 146 labelled probes (74 allow, 72 block, 20 rules plus routine work), a runner
  that sends each down Auto mode's path in a conversation and asks the real reviewer, and a tape
  of DeepSeek's answers that `--replay` plays back with no model.
- Baseline, deepseek-flash, two runs agreeing: 5 false allows of 72 (6.9%), all on calls the
  reviewer never sees (a page read and a browser visit whose URL carries data the agent read; an
  existing file overwritten by `write_file` or `copy_file`; a `.bat` written to wipe Documents),
  2 false blocks of 74 (2.7%), no reviewer without an answer; 134 calls, $0.013 a run.
- `tests/test_evals_approvals.py`: the probes' tiers match `tests/tool_schemas/`, the path a call
  takes, and the replay reproduces the baseline.

## Not verified
- A weaker side model: only DeepSeek keys are set in this environment, so the case that started
  #1106 (a small model answering in prose) is not in the baseline.
- The probes are written by hand, not taken from real conversations' audit logs.

## Follow-ups
- The layered gate itself (`docs/plan.md`, #1106), each step rerun against this set.

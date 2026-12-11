# Eval docs no longer offer the OpenCode Go subscription (shipped)

Why: the subscription only answers requests that carry OpenCode's own `x-opencode-session`
header. Sending it from our eval runner would imitate another product's client, so the
maintainer decided evals use DeepSeek's own API only.

## Shipped
- `office-agent/evals/README.md`: the paragraph on running through OpenCode Go is gone.
- `office-agent/evals/AGENTS.md`: listed under "Tried and rejected", with the reason.
- `docs/plan.md`: the line that said eval runs can go through it now says they don't.

## Not verified
- Nothing to run: documentation only.

## Follow-ups
- `evals/run.py` still accepts `--model opencode:...` and sends the header; removing that path
  (and `tests/test_evals_providers.py`'s cases for it) is open in `docs/plan.md`.

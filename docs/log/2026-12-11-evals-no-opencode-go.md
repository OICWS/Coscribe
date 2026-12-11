# Evals no longer run through the OpenCode Go subscription (shipped)

Why: the subscription only answers requests that carry OpenCode's own `x-opencode-session`
header. Sending it from our eval runner imitates another product's client, so the maintainer
decided evals use DeepSeek's own API only, and that the path that sent it goes too.

## Shipped
- `office-agent/evals/run.py`: the `opencode:` model prefix, its endpoint, key and headers are
  gone; `eval_providers` offers DeepSeek only, and `has_key` checks `DEEPSEEK_API_KEY`.
- `tests/test_evals_providers.py`: an OpenCode Go key in the environment offers no second
  provider.
- `office-agent/evals/README.md`: the paragraph on running through OpenCode Go is gone.
- `office-agent/evals/AGENTS.md`: listed under "Tried and rejected", with the reason.
- `docs/plan.md`: the line that said eval runs can go through it now says they don't.

## Not verified
- No eval was run: the default model and provider are unchanged.

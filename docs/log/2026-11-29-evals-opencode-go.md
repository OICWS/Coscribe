# Evals can run DeepSeek through an OpenCode Go subscription (shipped)

Why: eval runs on `deepseek-flash` are billed per token, about $2.5 for a full OfficeVal dev
pass. An OpenCode Go subscription serves the same DeepSeek models from a monthly allowance.

## Shipped
- `evals/run.py`: a model named `opencode:<id>` runs at `https://opencode.ai/inference/go/v1`
  with the key in `OPENCODE_GO_API_KEY` (or `OPENCODE_GO_API`). It uses the product's DeepSeek
  model class, which sends `reasoning_content` back with tool calls and takes the same effort
  levels as direct DeepSeek. Every request carries `User-Agent: coscribe-evals/1` and one
  `x-opencode-session` per run. A run checks that the named model's key is set, rather than
  always asking for DeepSeek's. `evals.external` uses the same path. Such a run's `cost` is left
  empty, because the subscription does not bill per token.
- The model list was read from the endpoint on 2026-11-29: `deepseek-v4.1-flash` and
  `deepseek-v4-pro` are among them.
- OfficeVal dev tasks 089, 096 and 060 on `opencode:deepseek-v4.1-flash`:

  | Task | OpenCode Go | Direct DeepSeek (recent runs) |
  |---|---|---|
  | 089 | 1.0 | 1.0 |
  | 096 | 0.98 | 0.92 |
  | 060 | 0.68 | 0.45 |

  About 95% of input tokens hit the prompt cache, as they do directly. At direct prices the three
  runs would have cost $0.10.
- `evals/README.md` says how to run it.

## Not verified
- How far a full pass gets within the allowance. It resets in a 5-hour window (20% of the month)
  and a weekly one (50%), so a full pass may need splitting.

# A draft to sign or send holds only the facts the person gave (shipped)

Why: a synthetic user asked for an apology letter in chat (#1332). The first draft added a cause
already fixed, a booked delivery slot, a discount credited to the next invoice, part of the order
brought forward, an original date worked out from "five days late" stated as confirmed, and a letter
date. The rule against inventing facts lived only in the Docs and Word skills, which a draft in chat
never loads.

## Shipped
- The system prompt (`coordinator.py`) says a draft the person will sign or send, in a file or in
  the reply, holds only what they told you or their files say: no cause, promise, arrangement or
  date they did not give, a bracketed placeholder for what only they know, and the blanks listed
  after the draft. The prompt grows by 526 characters (about 130 tokens); every eval baseline taken
  before this change is stale (maintainer's decision in #1332).
- The Doc route eval has the reported request as `16-apology-chat` and `17-apology-doc`. A brief
  can list commitments a draft must not make (`made_up`); its draft, in the Doc or in the agent's
  reply, is read for those phrases and for days the brief did not name, and either makes it not
  valid. It now runs through OpenCode Go too (its key check follows `--model`).

## Not verified
- No model run yet: whether DeepSeek Flash follows the new rule on briefs 16 and 17, and whether
  the other briefs keep their route, needs the eval run named in the PR.

## Follow-ups
- None beyond the eval run.

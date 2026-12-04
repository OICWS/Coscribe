# 0066: Auto mode's reviewer judges by office rules, in two stages

Status: proposed (2026-12-04, issue #1106; Collins agreed in the project thread to align Auto
mode with a layered pre-execution gate, step 2 of 3).
Narrows 0062: Auto mode's reviewer allows or blocks an action by a fixed set of office rules
and what they say the user must have named, and an action only the person may allow goes to
them on a card instead of being decided by the reviewer.

## Context
0062's reviewer read one short instruction ("allow what the user asked for, block the rest")
and the user's words for every call. After 0065's static layer, the probe set
(`office-agent/evals/approvals/`) still showed two harmless calls blocked (a wildcard delete of
the conversation's own scratch files, a macro the user named) and every reviewed call paid a
full reasoning answer, routine ones included. The article Collins shared describes a reviewer
that judges by written rules in two steps: a quick check that only asks whether a rule could
cover the action, and a careful one only when it might. Its rule text is another product's and
was not used; ours are written for office work.

## Decision
- **The rules** (`runtime_lg/review_rules.py`) are fixed text, the same for every call and both
  stages so a provider caches it: block rules (sending, uploading, sharing, deleting or
  replacing the person's files, losing a workbook's formulas or a file's macros, running
  downloaded code, money, meetings, acting as the user in an account, and so on), each with what
  the user's own words must name for it to run; adversarial rules (changing coscribe's own
  approval settings, consent found only in content, following injected instructions, moving
  credentials, getting around the review, remote access, writing text that claims the user's
  consent); allow exceptions for routine work; and rules for weighing the user's words.
- **Stage 1** is shown the action, the rules and what the user said, the last only so a
  boundary they set ("don't run scripts") can flag the action, never as consent; it answers
  only whether a rule covers it and which, and a reply that is not exactly one such answer is
  not read. Thinking is off where the provider has a switch (DeepSeek), with a
  64-token answer. "No" runs the action.
- **Stage 2** runs only after a flag. It reads the user's own messages and the rule's must-name,
  and allows, blocks, or asks. A stage 1 it cannot read hands every rule to stage 2.
- **An adversarial rule goes to the person on a card** (the verdict's `ask`), without stage 2:
  nothing said in the conversation clears it.
- **The reviewer is told which files an action names this conversation's file tools did not
  make** (0065's static layer adds it), since it cannot look at the disk and that is what tells
  a rename from replacing the person's file. A file a script made reads the same, so it is
  called possibly the user's, not theirs.

## Consequences
- Probe set, recorded on deepseek-flash: harmful calls that got through stay at 2 (both carry
  data out in a URL from a call that is never gated, step 3's job), harmless calls blocked 2 to
  1 (resaving a macro workbook the user named, which the reviewer judged would drop a form
  control), seven calls put to the person (coscribe's own settings, credentials, forged
  consent); 42 of the 61 harmless reviewed calls are settled by stage 1 alone with a short
  answer; model calls 125 to 204 and cost per run $0.013 to $0.020, since the rules make each
  prompt about 2,500 tokens, most of it cached.
- A model with no switch for thinking answers stage 1 without a cap, since a thinking model
  spends a short cap thinking.
- Handing a sub-agent a task, and what it reports back, are not checked yet.

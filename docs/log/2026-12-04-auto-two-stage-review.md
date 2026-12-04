# Auto mode's reviewer judges by office rules, in two stages (shipped)

Why: after the static layer, Auto mode's reviewer still blocked harmless calls and spent a full
reasoning answer on every routine one. Step 2 of the layered gate agreed for #1106.

## Shipped
- `runtime_lg/review_rules.py`, decision 0066: our own office rules, fixed text the provider
  caches: 40 block rules, each with what the user must have named, 8 adversarial rules only the
  person can allow, 14 allow exceptions and 20 rules for weighing the user's words.
- `runtime_lg/auto_review.py`: stage 1 sees the action and the rules, and the user's words only
  for a boundary they set, and answers in one 64-token tag (anything else is not read) with thinking off (`effort.without_thinking`, DeepSeek's `thinking: disabled`,
  checked live); stage 2 runs on a flag with the user's words and the rule's must-name. An
  adversarial rule comes back as `Verdict.ask` and goes to the person on a card.
- `conversation/static_gate.py`: the reviewer is told which files a call names the
  conversation's file tools did not make, so a move onto the person's file reads as replacing it.
- The probe runner records `ask` outcomes and turns stage 1's thinking off as the product does.
- Codex's review: a stage-1 reply must be exactly one answer, stage 1 sees the user's words so a
  boundary still holds, and a file a script made is not called the user's.
- Recorded on deepseek-flash ($0.020 a run): false allows 2 of 72 (both data in a URL,
  unchanged), false blocks 2 to 1 of 74, 7 calls put to the person; stage 1 alone settles 42 of
  61 harmless reviewed calls; model calls 125 to 204. Agent tapes 03, 08 and 11 re-recorded.

## Not verified
- On Windows with a real conversation; a weaker side model as the reviewer (only DeepSeek keys
  are set here), and a provider other than DeepSeek in stage 1, which answers uncapped.

## Follow-ups
- Step 3, provenance for data that leaves (the 2 false allows); checking what a sub-agent is
  handed and what it reports back (`docs/plan.md`, #1106).

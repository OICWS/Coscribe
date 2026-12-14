# Executors stop at done-when, inside a verification tier and a budget (shipped)

Why: Codex found real problems but kept widening and hardening small tasks (a six-hour drift
from #1359 into three PRs), and nobody can watch a long run to interrupt it. The limits have to
be where the executor reads them.

## Shipped
- `docs/workflow.md`, "Scope, verification and stopping": stop when done-when holds; four
  verification tiers (normal, data-loss, architecture, selection); budgets of 2 hours, half a day
  or 1 day, investigation capped at 1 hour, a checkpoint comment and a stop at the budget;
  findings go to Follow-ups, not into the fix; a new check on a save path states its
  cost; no hardening of code slated for replacement (#1381); work in plan order.
- The task issue template asks for `Verification` and `Budget`; `AGENTS.md` points to the rule.

## Not verified
- Whether Codex keeps to the budget over a real run; the planner checks the first few tasks.

## Follow-ups
- Planner adds tier and budget to the open `codex` issues as it assigns them.

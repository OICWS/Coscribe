# Hand off batches and review bug fixes independently

Collins confirmed the division of work in #1341. Batches can keep moving while a prerequisite
is in review. The person who plans a fix and the person who implements it cannot accept it.

## Shipped
- `docs/workflow.md` maps the session names to their responsibilities. Planner writes both
  handoffs. dots can forward them unchanged and checks eligible batch PRs. Collins has final say.
- Rule 8 and `office-agent/CLAUDE.md` cover declared dependencies, prerequisite-first merges,
  syncing and rechecking on the resulting head. Main Dev leaves a checkpoint and stops
  once only outside steps remain.
- The #1607 rules are included here. dots records confirmed defects in #1609, Fix implements,
  and Quality independently verifies and merges fixes with the required marker and a
  regression test on the reported sample. A batch PR touching the same file goes first.
- `docs/start-guide.md` points contributors to the same checklist and screenshot rules.

## Not verified
- These documents describe the human review process. They do not enforce GitHub permissions.

# "Allow replacing this file" is a switch, as in Settings (shipped)

Why: the "Future runs" card of a workflow task's Settings tab had a raw checkbox where Settings
uses a switch, and its other controls departed from the shared ones (#1106).

## Shipped
- "Allow replacing this file" is the shared `ToggleSwitch` in a row: the words and a line on
  what it means on the left, the switch on the right.
- The step picker is the shared `SelectMenu` (field), the report path field uses `inputClass`,
  and the card's frame matches "What this task can reach" above it.
- The error line now has a colour: it pointed at `--error`, which does not exist, and uses
  `--danger` like its neighbours.

## Not verified
- Screenshots and `workflow-approvals.spec.ts` (now clicks the switch): the planner runs them.

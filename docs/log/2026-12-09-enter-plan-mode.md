# EnterPlanMode: the model turns plan mode on itself (shipped)

Why: step 7 of #1207. Plan mode (research read-only, then ExitPlanMode for the person's approval)
came on only when the person picked it from the mode pill; before a large task the model could
ask for a plan's approval, but nothing stopped its research from changing files first.

## Shipped
- `conversation/plan_mode_entry.py`: `EnterPlanMode()`, deferred, READ tier. It switches the
  conversation to plan mode, sends the open tab the new state (the mode pill shows Plan) and
  tells the model what runs there and that ExitPlanMode's approval ends it. It only takes
  permissions away, so it asks no one; the person can turn it off from the pill. In an
  unattended run (a workflow or a scheduled task) it switches nothing and says to do the work,
  as ExitPlanMode's unattended answer already does. Already on, it says so.
- Built in `agent_assembly.py` after the tools sub-agents take. The chat row reads "Turned plan
  mode on".
- Not added to the coordinator's instructions: it is found through ToolSearch, and the existing
  advice (ask for the plan's approval before a large task) is unchanged.
- Tests: `tests/web/test_chat_modes.py` (a turn: the tool turns plan mode on, the state event
  shows it, the next Write is refused without a card, a second call says it is already on) and
  `tests/test_plan_mode_entry.py` (unattended, already on).

## Not verified
- Whether models reach for it without a mention in the instructions; worth a look in the next
  eval run before deciding to name it there.

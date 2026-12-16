# [runtime] Opt a bounded scheduled read step into the Python executor (#1488)

## Shipped

Keep LangGraph as the default. COSCRIBE_WORKFLOW_AGENT_EXECUTOR=python selects the Python loop only for scheduled bounded typed steps with fixed direct read tools and no delegation or auto review. The outer workflow owns typed output acceptance and retries. The journal binds the plan, messages, matching approval and usage to one attempt. Existing graph checkpoints and Python journals take precedence over a later preference change. Both paths use the same authorization and dispatch policies.

## Checked

112 tests passed across the two workflow suites, effect receipt tests, scheduled web entry and component cards. Compared a two-call batch with one approval and one refusal across restart and preference reversal, token exhaustion and continuation, cached usage, typed output and terminal replay. Injected cancellation during authorization and changed a paused plan. The receipt controls cover duplicate dispatch and interruption. Backend fast checks passed including 25 import contracts.

## Not verified

No live evaluation or default switch. The read-only surface excludes deferred tools, writes and sub-agents. The existing model and tool libraries and outer graph remain installed.

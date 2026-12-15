# Workflow decisions for Collins (#843)

**Collins, can we mark foreground L3 delegation done and keep additions without a failure as a separate design question?** All 14 records were accepted on 2026-11-21 in #1022. None blocks delegation. The first two govern it directly. #954 shipped it and #964 accepted 0051. High/full steps may start four foreground children per pass. Bounded steps cannot delegate. Children inherit restrictions and return approval work to the parent.

| ADR | Choice | Already built | If reversed | Advice |
|---|---|---|---|---|
| 0028 | Choose autonomy per step | Agent permissions and L3 delegation | Redesign consent for saved steps and children | Accept with 0051 |
| 0043 | Ask before more tokens | Step and run budgets include child usage | Replace shared spending limits | Accept |
| 0029 | Stop tests at marked irreversible steps | Test runner and explicit live option | Require another barrier before real effects | Accept |
| 0031 | Type inputs and branch by value | Forms, choices and loop exits | Migrate saved routing rules | Accept |
| 0032 | Declare failure policy | Retry, skip and fallback records | Rework recovery and prevent duplicate effects | Accept |
| 0033 | Pause for answers or time | Checkpointed asks and waits | Migrate paused runs | Accept |
| 0034 | Remember values and trigger on changes | Task memory, intervals and file watches | Replace stored state and trigger cursors | Accept |
| 0035 | Call and version tasks | Isolated nested runs and saved versions | Replace permission boundaries and replay references | Accept |
| 0036 | Run isolated lanes together | Parallel checkpoints and ordered prompts | Serialize lanes and migrate pending approvals | Accept |
| 0037 | Describe tasks in words | Overview and Settings tabs | Rework navigation and task summaries | Accept with 0054 |
| 0038 | Show results first | Run result card and expandable steps | Change report presentation only | Accept |
| 0039 | Poll read-only connectors | Deduplication and start limits | Replace polling or require manual starts | Accept |
| 0040 | Receive keyed local events | Loopback webhook and input mapping | Migrate local senders and secrets | Accept |
| 0042 | Add recovery steps only after unresolved failure | Bounded repair plan and write approvals | Remove automatic repair or define new consent | Accept |

Keep all existing decisions. The remaining question is what permission a successful run would need to add work. 0042 only covers failure recovery.

## Evidence

- [Decision index](../decisions/README.md) and [the acceptance commit](https://github.com/OICWS/Coscribe/pull/1022).
- [Step limits](../../office-agent/src/coscribe/workflows/agent_step.py),
  [child runner](../../office-agent/src/coscribe/runtime_lg/workflow_sub_agents.py)
  and [runner tests](../../office-agent/tests/test_workflow_agent_runner.py).
- [Task and run views](../../office-agent/frontend/src/components/workflow/),
  [workflow engine](../../office-agent/src/coscribe/workflows/),
  [connector tests](../../office-agent/tests/test_connector_trigger.py)
  and [local event tests](../../office-agent/tests/web/test_webhook.py).

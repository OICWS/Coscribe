# Route Agent and Code through one delegate attempt (#1384)

## Shipped

Agent and Code pass a v1 plan with step input, limits and task ID. Both propose calls and return usage and typed reports through the scheduled runner's AgentCall and AgentReply contract. The host checks attempts and owns approvals, progress, final status and stop attribution. The graph adapter owns child messages, transcript and resume commands. Direct LangGraph imports under office-agent/src/coscribe fell from 26 application files on main to 25.

## Checked

Recorded 12 fake delegate cases on main (2ae2d795) and replayed them through the boundary. Status, token and tool counts, report, error and stop requester matched after normalizing task IDs and temporary paths. Cases include success, approvals, repeated failures (#1415), foreground replies (#1432) and Stop. Injected a stale approval and final report, then reopened the task to check that neither was accepted. 177 focused pytest cases passed, including workflow delegates and module cards. Backend fast checks passed.

## Not verified

Live providers, Windows and the full suite.

## Follow-ups

None.

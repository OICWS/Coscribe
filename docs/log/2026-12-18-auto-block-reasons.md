# Tool refusals say who blocked the call (shipped)

A rejected call in Auto mode could tell the model and the person reading the step that
the person had clicked Reject, even when no approval card appeared.

## Shipped

- Automatic review and rule refusals start with “Auto mode blocked this:” and include
  the reason. A rejection on a person's card keeps its wording.
- The chat and workflow runners keep rejected calls as errors. A scripted test also
  checks the unattended eval recorder with the script exemption disabled for that test.

## Not verified

- No live model or browser session. WebSocket tests check the result used for step details.

## Follow-ups

- None.

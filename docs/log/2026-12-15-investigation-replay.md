# Wait for the investigation to finish before replaying it (#1378)

## Shipped

The scheduled workflow test waits for the new conversation to become ready before opening
its socket. A timeout now fails at that boundary. The test still checks the investigation
prompt, the answer in replay and the conversation title. No runtime change or retry.

## Checked

Delaying only the fake investigation answer by six seconds reproduced the prompt-only replay
from #1447. The same delay with the completion check returns the answer.

## Not verified

No live model or real scheduled job was used.

## Follow-ups

None.

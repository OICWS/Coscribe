# Guard model changes before sending history (Bug 411, partly shipped)

Why: a smaller model can receive a conversation it cannot summarize. An unattended
task can also continue on its previous model after a failed switch.

## Shipped
- Check visible history, fixed input and the last reported input against the
  destination's automatic compaction threshold. Allow effort-only changes.
  During a reply keep the current behavior for equal and larger windows.
- Keep a disabled saved choice on disk. If the fallback model cannot fit the
  history, return the unsent draft with guidance to choose a larger window.
- Stop scheduled work and investigations on a failed model switch. Workflow
  model resolution still fails the step directly.

## Review corrections
- Localize the fallback and active-reply refusals using the existing error
  codes and keep the unsent draft attached to its request.
- After a confirmed rewind, check the retained messages and their latest
  reported usage. A removed turn no longer blocks a switch. The retained
  input still blocks a switch at the destination's compaction threshold.

## Not verified
- Provider tokenization, live models and desktop rendering. Estimates are
  conservative. Explicit compaction before switching remains separate.

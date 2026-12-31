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

## Not verified
- Provider tokenization, live models and desktop rendering. Estimates are
  conservative. Explicit compaction before switching remains separate.

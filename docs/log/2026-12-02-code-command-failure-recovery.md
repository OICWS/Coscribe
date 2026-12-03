# Give the parent conversation a Code command failure sooner (shipped)

Repeated command failures could keep a delegated Code task busy while the parent waited for its report.

## Shipped

- Four consecutive unsuccessful Code commands interrupt the Codex turn and return the first error to the parent. A successful command resets the failure count. The failure detail is redacted before it reaches conversation state.
- The Code adapter test runs failed PowerShell variants against a synthetic Chinese filename and verifies the interrupt and reported error.

## Not verified

- A live Windows run with a Flash model.

## Follow-ups

- #1196 tracks steering during a foreground delegation, routing short Office tasks, and recovery for ordinary subagents.

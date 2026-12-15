# Read scheduled run status and pending pauses (#1384, partly shipped)

## Shipped

- The scheduled runner and workflow engine use `RunState` to interpret a successful
  turn's checkpoint. A prompt interrupt needs a person. A workflow wait step can wake
  automatically. Reading a checkpoint emits no step events and never resumes execution.
- Scheduled run controls and the wake scan use the run owner's recorded state.
  A checkpoint can lag an accepted [PDF answer](2026-12-14-pdf-answer.md).
  The public record supplies the pause ID only when one exists. Older runs keep
  their original history and approval restrictions.
- Tests compare both reads against the previous interpretation of the same paused
  snapshots and check that a failed read propagates.

## Not verified

The packaged Windows app and live providers. Tests use local workflows and a scripted model.

## Follow-ups

Transcripts, attachment references and tool outcomes remain separate [query work](../office-runtime.md).

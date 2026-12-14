# An Office job can outlive a conversation (design)

A question can refer to an older task than the one the executor sees. A file can be
complete after an interrupted run. Neither a checkpoint nor a failed step on its own
settles what may happen next.

## Shipped

- [Decision 0077](../decisions/0077-office-job-recovery.md) and the [job protocol](../office-runtime.md)
  define the responsibilities of the runtime, document service, Python executor and client.
  This changes the design for paused approvals in 0035. The app still runs the existing code.
- The [validation plan](../office-runtime-validation.md) records controls for retries,
  authority, delegation and delivery. A process exit before staging the approved PDF
  exposed two recovery behaviors with identical step records. Controlling the order of
  checkpoint writes reproduced both. After replacement the copy recovered without a
  duplicate insertion. The two input PDFs stayed byte-identical.
- Python wheels for the PDF engine and standalone MCP adapter passed independent SDK
  checks over stdio and loopback HTTP without the app or LangGraph. Seven pairs of
  read-only fixtures agreed between the graph and an isolated three-step test loop.
- On Linux two Python processes reduced queue delay for the 32-page PDF compared with
  two threads. A Rust supervisor saved 6.4 MiB over a Python supervisor. Its queue delay
  was lower in half the pairs. Neither measure met the threshold for changing language.

## Not verified

- A general job owner, simultaneous real clients, live provider effects, forced power
  loss, open Office files and packaged Windows installation and rollback.

## Follow-ups

- Make the single PDF pause and answer durable before broadening recovery. Compare
  checkpoint readers, a fixed graph-free job and host choices in that order. See
  [the plan](../plan.md), #1381 and #1384.

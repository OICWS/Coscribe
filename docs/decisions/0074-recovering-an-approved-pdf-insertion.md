# 0074: Recovering an approved PDF insertion

Status: proposed (2026-12-12, #1385). Narrows 0035 for this one workflow shape.

## Context
A process can exit between replacing a PDF and recording a successful step. Repeating an
insertion then adds the same page twice. A page number can also change meaning during a pause.

## Decision
For a scheduled workflow with one unconditional approval followed by one literal `EditPdf`
insertion, bind the operation to the run and step. Before asking, record a digest of the task,
inputs and permissions, the resolved paths and the file digests, including whether a copy
already exists. Refuse stale or missing evidence. A new run gets its own decision.
The runtime checks the task, attempt and latest approval under the run lock before recording
intent or confirming a result. Asking again revokes the previous answer, even if an older
checkpoint still leads to the edit. The PDF tool checks current access, prepares the approved
bytes and serializes publication by destination.

| Last durable evidence | What a retry can do |
|---|---|
| Revisions only | Follow the checkpoint. Prepare only with approval and matching revisions. |
| Candidate digest and report | Verify the actual destination. A missing or different result requires inspection. |
| Verified receipt | Recheck the bytes and page count before returning the saved result. |

Stop can win until the worker claims publication. Once claimed, Stop reports a conflict.
An uncertain write cannot enter an automatically generated recovery plan.

## Consequences
One app process owns the run. External writers can still race the final file check. Sudden
power loss and recovery across processes are outside this guarantee. A killed worker may leave
a temporary file. Inspect it and the destination before starting over. Before downgrading,
finish or abandon these runs and keep copies of the files. Older versions ignore the receipt.
Called, conditional, computed and multi-operation edits keep their existing behavior.

Retired wording: "A run still reads its task's current definition at each action, as before; versions record it, they do not pin it."

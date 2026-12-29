# Recover an interrupted model reply without repeating completed tools (shipped)

Why: task 49-11b in #2102, Bug 425 in #2065. A prematurely ended reply could be mistaken for a complete answer or tool call. Retaking the whole turn could also repeat completed work.

## Shipped

- Check terminal evidence on the covered model routes, keeping valid provider-specific finish signals. Retry a cut individual interactive model request once; do not restart the graph or the user's request. Explicit incomplete or invalid tool outcomes fail rather than dispatch incomplete work.
- Replace only the failed invocation's transient text and previews, preserving earlier completed narration and stored tool results. Deliberate Stop stays a Stop. Reconnection uses the existing saved-request/history reconciliation rather than sending the user's request again.
- Explain when an authorized action's result could not be durably recorded; verify the actual outcome before retrying. Existing result replay and approval checks remain.
- On the current base, 18 of 47 compatible synthetic regression controls reproduced failures; all 47 passed after the correction. The synchronized candidate passed 184 focused Python and 67 frontend controls. The normal local fast check passed 1,573 frontend tests across 216 files on the supported Node 22.24.0 runtime; native and hosted checks remain required. Actual production-browser synthetic sessions passed 24 combinations across English and Simplified Chinese, light and dark, including explicit manual approval and uncertain result handling.

## Not verified

- Windows: native desktop reconnect and transport interruption.
- Real model: real provider and gateway behavior, frequency and cost. No paid or real-key call was made.

## Follow-ups

- Request IDs and durable effect receipts do not provide arbitrary exactly-once behavior across crashes, fresh tool IDs or external actions whose outcome cannot be verified. Gemini incremental partial-argument reconstruction was not added; the checks cover missing and known explicit non-success terminal outcomes. Keep these limits visible and use the existing user-controlled follow-up path.

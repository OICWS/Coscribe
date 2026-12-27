# Tool titles when a turn ends without a result (shipped)

A file search stopped before it returned could say “Found files” both immediately
and after reopening the conversation.

## Shipped
- Detailed chat now says “Outcome unknown” or “结果未知” next to the action when
  the turn ended without a result. The same wording covers the exact placeholder
  that saved history uses for an unanswered call.
- Grouped titles count these actions separately. Finished calls keep their results
  and names. Live calls, approvals and Simple view keep their existing behavior.

## Not verified
- Windows desktop and a live provider. The check used Chromium with a scripted
  local model and a delayed file search.

## Follow-ups
- Saved history has no separate flag for the placeholder. A real saved result
  identical to that entire sentence is indistinguishable in the title.

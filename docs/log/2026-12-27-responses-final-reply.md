# Keep the final reply after a plan check (shipped)

A plan check can put two model replies in the same segment of a chat turn. With OpenAI Responses,
combining the replies' different fractional timestamps could end the turn with an error.

## Shipped
- The interactive runner combines only streamed tool arguments and token counts. Each reply
  keeps its own ID, timestamp and metadata. The chat shows both paragraphs in order.
- A local Responses stream exercises the native SDK, a task creation, the plan check and the
  reopened chat. A second test checks split tool arguments and the segment's token totals.

## Not verified
- Live OpenAI accounts and the Windows desktop. The provider checks continue in #1992.

# Native Office tool routing evaluation (shipped)

The timed sessions in #1539 showed that a long turn could spend most of its time before the
first correct file or after the file was ready. The agentic runner can now distinguish the two.

## Shipped
- Six opt-in single-turn tasks generate their own inputs and independently check the final copies.
- Per-task results include native, script, search and total tool calls, first observed valid file
  time and final reply time. [Run instructions](../../office-agent/evals/README.md#native-tool-routing-one-turn).

## Not verified
- Routing and latency of a live model. Only scripted answers ran here.

## Follow-ups
- Dots runs the live comparison separately under the existing evaluation budget.

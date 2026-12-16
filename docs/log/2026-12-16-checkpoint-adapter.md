# [runtime] Open shared SQLite checkpoints through the graph adapter (#1384)

## Shipped

The CLI and web server now open the same SQLite path through CheckpointConversations.open. The host installs the graph operations consumed by WorkflowRun. No application module outside runtime_lg imports LangGraph. Direct imports fell from eight files to six. The fixed PDF path remains independent.

## Checked

The import test identified all three leaking modules before the change. A legacy SQLite writer created a paused run and a conversation. Both were reopened through the new adapter and the resumed step wrote once. 107 tests passed covering fake model replay, failed reads, pauses, parallel work, chat history and PDF. Backend fast checks passed including all 25 import contracts.

## Not verified

No packaged desktop run or live provider calls. Standalone graph hosts must load runtime_lg before constructing a graph workflow.

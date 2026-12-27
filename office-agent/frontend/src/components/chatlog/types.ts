import { type LogItem } from "../../state/reducer";

export type { ToolOrApprovalItem } from "../../lib/transcriptGrouping";

export type TaskDraftItem = Extract<LogItem, { kind: "task_draft" }>;

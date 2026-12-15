/** One decision as recorded by the local audit log. */
export interface ActivityEntry {
  timestamp: string;
  thread_id: string;
  tool_name: string;
  arguments: Record<string, unknown>;
  decision: "approve" | "reject";
  reason: string;
  reason_text: string;
  detail: string | null;
}

export interface ActivityPage {
  entries: ActivityEntry[];
  next_before: number | null;
  has_file: boolean;
}

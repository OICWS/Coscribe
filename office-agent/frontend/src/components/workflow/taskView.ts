import { readStored, writeStored } from "../../lib/storage";
/** Which way a scheduled task's page reads: plain for most people, every detail for whoever
 * builds workflows. A viewer's own preference, so it stays in this browser. */
export type TaskView = "simple" | "detailed";

const KEY = "coscribe.taskView";

export function loadTaskView(): TaskView {
  return readStored(KEY) === "detailed" ? "detailed" : "simple";
}

export function saveTaskView(view: TaskView): void {
  writeStored(KEY, view);
}

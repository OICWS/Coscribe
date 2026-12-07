import { useState } from "react";
import { readStored, writeStored } from "./storage";

/** Which way a scheduled task's page reads: plain for most people, every detail for whoever
 * builds workflows. A viewer's own preference, so it stays in this browser. */
export type TaskView = "simple" | "detailed";

const KEY = "coscribe.taskView";

export function loadTaskView(): TaskView {
  try {
    return localStorage.getItem(KEY) === "detailed" ? "detailed" : "simple";
  } catch {
    return "simple";
  }
}

export function saveTaskView(view: TaskView): void {
  try {
    localStorage.setItem(KEY, view);
  } catch {
    // A blocked storage only costs the remembered choice.
  }
}

const TASK_DETAILS_PREFERENCE = "coscribe.taskDetailsOpen";

export function useTaskDetailsPreference(threadId: string) {
  const [taskPanelDefault, setTaskPanelDefault] = useState(
    () => readStored(TASK_DETAILS_PREFERENCE) === "true",
  );
  // Explicit choices for conversations already visited in this page load override the default.
  const [taskPanelChoice, setTaskPanelChoice] = useState<Record<string, boolean>>({});
  const chooseTaskPanel = (open: boolean) => {
    setTaskPanelChoice((choices) => ({ ...choices, [threadId]: open }));
    setTaskPanelDefault(open);
    writeStored(TASK_DETAILS_PREFERENCE, String(open));
  };
  return [taskPanelChoice[threadId] ?? taskPanelDefault, chooseTaskPanel] as const;
}

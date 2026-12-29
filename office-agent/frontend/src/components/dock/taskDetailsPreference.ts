import { useState } from "react";
import { readStored, writeStored } from "../../lib/storage";

const TASK_DETAILS_OPEN = "coscribe.taskDetailsOpen";

/** Whether Task Details shows: closed until the person opens it, then their last choice, kept in
 * this browser. A choice made in a conversation this page load holds for that conversation. */
export function useTaskDetailsPreference(threadId: string) {
  const [preferred, setPreferred] = useState(() => readStored(TASK_DETAILS_OPEN) === "true");
  const [chosen, setChosen] = useState<Record<string, boolean>>({});
  const choose = (open: boolean, remember: boolean) => {
    setChosen((choices) => ({ ...choices, [threadId]: open }));
    if (!remember) return;
    setPreferred(open);
    writeStored(TASK_DETAILS_OPEN, String(open));
  };
  return [chosen[threadId] ?? preferred, choose] as const;
}

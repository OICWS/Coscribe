import { useEffect, useState } from "react";

/** The memory dialog of a conversation: open or not, and at which file. A reference elsewhere on the
 * page opens it with a `coscribe:memory` event. It closes when `scope` (the workspace shown) changes. */
export function useNotesLink(threadId: string | undefined, scope: string) {
  const [dialog, setDialog] = useState<{ file?: string; revision?: string } | null>(null);
  const [shown, setShown] = useState(scope);
  if (shown !== scope) {
    setShown(scope);
    setDialog(null);
  }
  useEffect(() => {
    if (!threadId) return;
    const show = (event: Event) => {
      const { detail } = event as CustomEvent<{ threadId: string; file: string; revision?: string }>;
      if (detail?.threadId === threadId) {
        setDialog({ file: detail.file, revision: detail.revision });
      }
    };
    window.addEventListener("coscribe:memory", show);
    return () => window.removeEventListener("coscribe:memory", show);
  }, [threadId]);
  return { dialog, setDialog };
}

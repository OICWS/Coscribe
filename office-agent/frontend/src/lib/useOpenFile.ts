import { useCallback, useEffect, useMemo, useState } from "react";
import type { OpenFile } from "../types/wire";

type Selection = { threadId: string; path?: string };

function useSnapshot(selection: Selection) {
  const [snapshot, setSnapshot] = useState<{ selection: Selection; file?: OpenFile }>();
  // A turn or an unrelated render must never silently advance the viewer's revision.
  useEffect(() => {
    const { threadId, path } = selection;
    if (!path) return;
    const request = new AbortController();
    const url = `/api/threads/${encodeURIComponent(threadId)}/open-file?path=${encodeURIComponent(path)}`;
    void fetch(url, { signal: request.signal, cache: "no-store" })
      .then((response) => response.ok ? response.json() as Promise<OpenFile> : undefined)
      .catch(() => undefined)
      .then((file) => {
        if (!request.signal.aborted) setSnapshot({ selection, file });
      });
    return () => request.abort();
  }, [selection]);
  const current = snapshot?.selection === selection ? snapshot : undefined;
  if (!selection.path || current?.file) return { file: current?.file, problem: undefined };
  const problem = current
    ? "Couldn't verify the open file. Reopen or close it before sending."
    : "Checking the open file. Please send again in a moment.";
  return { file: undefined, problem };
}

export function useOpenFile(threadId: string, viewer: string | undefined, filesOpen: boolean) {
  const panel = useMemo(() => ({ threadId, path: viewer }), [threadId, viewer]);
  const [tab, setTab] = useState<Selection & { panel: Selection }>();
  const preview = useCallback((id: string, path: string | null) => {
    if (id === threadId) setTab(path ? { threadId: id, path, panel } : undefined);
  }, [threadId, panel]);
  const inline = filesOpen && tab?.threadId === threadId ? tab : undefined;
  // Keep both revisions pinned while both panels are open. A newer selection takes priority.
  const viewerFile = useSnapshot(panel);
  const inlineFile = useSnapshot(inline ?? CLOSED);
  return { preview, ...(inline && (inline.panel === panel || !viewer) ? inlineFile : viewerFile) };
}

const CLOSED: Selection = { threadId: "" };

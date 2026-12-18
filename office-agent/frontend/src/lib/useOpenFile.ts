import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import type { PanelWindowAction } from "./panelWindows";
import type { OpenFile } from "../types/wire";

type Selection = { threadId: string; path?: string; docVersion?: string };
type Adopt = (threadId: string, path: string, docVersion?: string) => void;
export const ViewerAdopted = createContext<Adopt | undefined>(undefined);

/** Only the viewer that actually adopted content may advance its message context.
 * A refresh request can fail or be ignored because the editor still has local changes. */
export function useViewerContent(threadId: string, path: string | undefined, content: unknown, docVersion?: string) {
  const adopt = useContext(ViewerAdopted);
  useEffect(() => {
    if (path && content !== undefined && content !== null) adopt?.(threadId, path, docVersion);
  }, [threadId, path, content, docVersion, adopt]);
}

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
        if (request.signal.aborted) return;
        // A Doc version is the first 32 characters of its SHA-256. A second writer
        // between the editor's save and this read must not silently replace it.
        const matches = !selection.docVersion || file?.revision.startsWith(selection.docVersion);
        setSnapshot({ selection, file: matches ? file : undefined });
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
  const [opening, setOpening] = useState(0);
  const panel = useMemo(() => ({ threadId, path: viewer, opening }), [threadId, viewer, opening]);
  const [adopted, setAdopted] = useState<Selection & { panel: Selection }>();
  const adopt: Adopt = useCallback((id, path, docVersion) => {
    if (id === panel.threadId && path === panel.path) setAdopted({ ...panel, panel, docVersion });
  }, [panel]);
  const [tab, setTab] = useState<Selection & { panel: Selection }>();
  const preview = useCallback((id: string, path: string | null) => {
    if (id === threadId) setTab(path ? { threadId: id, path, panel } : undefined);
  }, [threadId, panel]);
  // A refreshed Files tab must not take focus back from a more recently opened viewer.
  const renewPreview = useCallback((id: string, path: string) => {
    setTab((shown) => shown?.threadId === id && shown.path === path ? { ...shown } : shown);
  }, []);
  const onPanelAction = (action: Extract<PanelWindowAction, { type: "preview" | "adopted" }>) => {
    if (action.type === "preview") preview(action.threadId, action.path);
    else if (action.inline) renewPreview(action.threadId, action.path);
    else adopt(action.threadId, action.path, action.docVersion);
  };
  const inline = filesOpen && tab?.threadId === threadId ? tab : undefined;
  // Keep both revisions pinned while both panels are open. A newer selection takes priority.
  const viewerFile = useSnapshot(adopted?.panel === panel ? adopted : panel);
  const inlineFile = useSnapshot(inline ?? CLOSED);
  const active = inline && (inline.panel === panel || !viewer) ? inlineFile : viewerFile;
  return { onPanelAction, preview, renewPreview, adopt, opening, reopen: () => setOpening((n) => n + 1), ...active };
}

const CLOSED: Selection = { threadId: "" };

import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import type { PanelWindowAction } from "./panelWindows";
import { isDocx, isXlsx } from "./viewers";
import { isPptx } from "./slides";
import type { OpenFile } from "../types/wire";

type Selection = { threadId: string; path?: string; fileRevision?: string };
type Adopt = (threadId: string, path: string, fileRevision?: string) => void;
export const ViewerAdopted = createContext<Adopt | undefined>(undefined);

/** Only the viewer that actually adopted content may advance its message context.
 * A refresh request can fail or be ignored because the editor still has local changes. */
export function useViewerContent(threadId: string, path: string | undefined, content: unknown, fileRevision?: string) {
  const adopt = useContext(ViewerAdopted);
  useEffect(() => {
    if (path && content !== undefined && content !== null) adopt?.(threadId, path, fileRevision);
  }, [threadId, path, content, fileRevision, adopt]);
}

function useSnapshot(selection: Selection) {
  const [snapshot, setSnapshot] = useState<{ selection: Selection; file?: OpenFile; stale?: boolean }>();
  // A turn or an unrelated render must never silently advance the viewer's revision.
  useEffect(() => {
    const { threadId, path } = selection;
    if (!path) return;
    // These viewers deliver the digest with the preview. A path alone can identify
    // a newer package while the viewer is still loading the previous one.
    if (!selection.fileRevision && (isDocx(path) || isXlsx(path) || isPptx(path) || /\.pdf$/i.test(path))) return;
    const request = new AbortController();
    const url = `/api/threads/${encodeURIComponent(threadId)}/open-file?path=${encodeURIComponent(path)}`;
    void fetch(url, { signal: request.signal, cache: "no-store" })
      .then((response) => response.ok ? response.json() as Promise<OpenFile> : undefined)
      .catch(() => undefined)
      .then((file) => {
        if (request.signal.aborted) return;
        // Office previews carry SHA-256. The Doc editor supplies its 32-character prefix.
        const matches = !selection.fileRevision || file?.revision.startsWith(selection.fileRevision);
        setSnapshot({ selection, file: matches ? file : undefined, stale: !!file && !matches });
      });
    return () => request.abort();
  }, [selection]);
  const current = snapshot?.selection === selection ? snapshot : undefined;
  if (!selection.path || current?.file) return { file: current?.file, problem: undefined };
  if (current?.stale) return { file: undefined, problem: "The open file is stale. Reopen it before sending." };
  const problem = current
    ? "Couldn't verify the open file. Reopen or close it before sending."
    : "Checking the open file. Please send again in a moment.";
  return { file: undefined, problem };
}

export function useOpenFile(threadId: string, viewer: string | undefined, filesOpen: boolean) {
  const [opening, setOpening] = useState(0);
  const panel = useMemo(() => ({ threadId, path: viewer, opening }), [threadId, viewer, opening]);
  const [adopted, setAdopted] = useState<Selection & { panel: Selection }>();
  const adopt: Adopt = useCallback((id, path, fileRevision) => {
    if (id === panel.threadId && path === panel.path) setAdopted({ ...panel, panel, fileRevision });
  }, [panel]);
  const [tab, setTab] = useState<Selection & { panel?: Selection }>();
  const preview = useCallback((id: string, path: string | null) => {
    if (id === threadId) setTab(path ? { threadId: id, path, panel } : undefined);
  }, [threadId, panel]);
  // Selecting a retained tool tab changes precedence, not which revision it adopted.
  const selectPanel = (id: "files" | "viewer") => {
    const priority = id === "files" ? panel : undefined;
    setTab((shown) => shown?.threadId === threadId && shown.panel !== priority ? { ...shown, panel: priority } : shown);
  };
  // A refreshed Files tab must not take focus back from a more recently opened viewer.
  const renewPreview = useCallback((id: string, path: string, fileRevision?: string) => {
    setTab((shown) => shown?.threadId === id && shown.path === path ? { ...shown, fileRevision } : shown);
  }, []);
  const onPanelAction = (action: Extract<PanelWindowAction, { type: "preview" | "adopted" }>) => {
    if (action.type === "preview") preview(action.threadId, action.path);
    else if (action.inline) renewPreview(action.threadId, action.path, action.fileRevision);
    else adopt(action.threadId, action.path, action.fileRevision);
  };
  const inline = filesOpen && tab?.threadId === threadId ? tab : undefined;
  // Keep both revisions pinned while both panels are open. A newer selection takes priority.
  const viewerFile = useSnapshot(adopted?.panel === panel ? adopted : panel);
  const inlineFile = useSnapshot(inline ?? CLOSED);
  const active = inline && (inline.panel === panel || !viewer) ? inlineFile : viewerFile;
  return { onPanelAction, preview, renewPreview, adopt, selectPanel, opening, reopen: () => setOpening((n) => n + 1), ...active };
}

const CLOSED: Selection = { threadId: "" };

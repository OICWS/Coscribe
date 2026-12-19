import { useViewerContent } from "../../lib/useOpenFile";
import { useCallback, useEffect, useState } from "react";
import { openThreadFile } from "../../lib/rest";
import { DeckNotBuilt, getSlideDeck, slideImageUrl, type SlideDeck } from "../../lib/slides";

export function useSlideDeck(threadId: string, path: string, editorKey: string, saves: number) {
  const file = JSON.stringify([threadId, path]);
  const request = JSON.stringify([file, editorKey, saves]);
  const [loaded, setLoaded] = useState<{ file: string; request: string; editorKey: string; deck: SlideDeck } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notBuilt, setNotBuilt] = useState(false);
  useEffect(() => {
    let live = true;
    getSlideDeck(threadId, path).then(
      (deck) => {
        if (!live) return;
        setLoaded({ file, request, editorKey, deck });
        setNotBuilt(false);
        setError(null);
      },
      (e: unknown) => {
        if (!live) return;
        setLoaded(null);
        setNotBuilt(e instanceof DeckNotBuilt);
        setError(e instanceof DeckNotBuilt ? null : e instanceof Error ? e.message : String(e));
      },
    );
    return () => {
      live = false;
    };
  }, [threadId, path, file, request, editorKey]);
  const open = (reveal: boolean) => void openThreadFile(threadId, path, reveal).then((e) => e && setError(e));
  // Remount the editor for an outside edit only once its preview has arrived.
  const current = loaded?.file === file ? loaded : null;
  useViewerContent(threadId, path, current?.deck.version ?? current?.deck, current?.deck.fileRevision);
  const imageKey = current?.request ?? request;
  const srcOf = useCallback((i: number) => slideImageUrl(threadId, path, i, imageKey), [threadId, path, imageKey]);
  // A fresh read can return the same file version. Only the request identifies when it is safe to edit again.
  const refreshing = loaded !== null && loaded.request !== request;
  return { deck: current?.deck ?? null, editorKey: current?.editorKey ?? editorKey, refreshing, error, notBuilt, open, srcOf };
}

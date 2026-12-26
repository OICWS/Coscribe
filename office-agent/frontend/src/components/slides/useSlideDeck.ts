import { useViewerContent } from "../../lib/useOpenFile";
import { useCallback, useEffect, useRef, useState } from "react";
import { openThreadFile } from "../../lib/rest";
import { DeckNotBuilt, getSlideDeck, slideImageUrl, type SlideDeck } from "../../lib/slides";

export function useSlideDeck(threadId: string, path: string, editorKey: string, saves: number, liveBuild = false) {
  const file = JSON.stringify([threadId, path]);
  const request = JSON.stringify([file, editorKey, saves]);
  const [loaded, setLoaded] = useState<{ file: string; request: string; editorKey: string; deck: SlideDeck } | null>(null);
  const reading = useRef<{ request: string; deck: Promise<SlideDeck> } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notBuilt, setNotBuilt] = useState(false);
  useEffect(() => {
    let live = true;
    const read = getSlideDeck(threadId, path);
    reading.current = { request, deck: read };
    read.then(
      (deck) => {
        if (!live) return;
        setLoaded({ file, request, editorKey, deck });
        setNotBuilt(false);
        setError(null);
      },
      (e: unknown) => {
        if (!live) return;
        // A failed refresh does not invalidate the last readable preview.
        if (!liveBuild) setLoaded(null);
        setNotBuilt(e instanceof DeckNotBuilt);
        setError(e instanceof DeckNotBuilt ? null : e instanceof Error ? e.message : String(e));
      },
    );
    return () => {
      live = false;
      reading.current = null;
    };
  }, [threadId, path, file, request, editorKey, liveBuild]);
  const open = (reveal: boolean) => void openThreadFile(threadId, path, reveal, true).then((e) => e && setError(e));
  // Remount the editor for an outside edit only once its preview has arrived.
  const current = loaded?.file === file ? loaded : null;
  useViewerContent(threadId, path, current?.deck.version ?? current?.deck, current?.deck.fileRevision);
  const imageKey = current?.request ?? request;
  const pictures = current?.deck.slides;
  const srcOf = useCallback((i: number) => slideImageUrl(threadId, path, i, imageKey, pictures?.[i]?.pictureRevision), [threadId, path, imageKey, pictures]);
  // A fresh read can return the same file version. Only the request identifies when it is safe to edit again.
  const refreshing = loaded !== null && loaded.request !== request;
  // A source save can finish before its preview arrives. Pin New slide to that exact
  // read, never to a later refresh or a different editor's ordering of the slides.
  const layoutDeck = () => {
    if (!refreshing) return Promise.resolve(current?.deck ?? null);
    const active = reading.current;
    return current?.editorKey === editorKey && active?.request === request ? active.deck : Promise.resolve(null);
  };
  return { deck: current?.deck ?? null, layoutDeck, editorKey: current?.editorKey ?? editorKey, refreshing, error, notBuilt: notBuilt && !current, open, srcOf };
}

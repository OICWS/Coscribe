import { useCallback, useEffect, useState } from "react";
import { openThreadFile } from "../../lib/rest";
import { DeckNotBuilt, getSlideDeck, slideImageUrl, type SlideDeck } from "../../lib/slides";

export function useSlideDeck(threadId: string, path: string, refreshKey: string) {
  const request = JSON.stringify([threadId, path, refreshKey]);
  const [loaded, setLoaded] = useState<{ request: string; deck: SlideDeck } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notBuilt, setNotBuilt] = useState(false);
  useEffect(() => {
    let live = true;
    getSlideDeck(threadId, path).then(
      (deck) => {
        if (!live) return;
        setLoaded({ request, deck });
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
  }, [threadId, path, request]);
  const open = (reveal: boolean) => void openThreadFile(threadId, path, reveal).then((e) => e && setError(e));
  const srcOf = useCallback((i: number) => slideImageUrl(threadId, path, i, refreshKey), [threadId, path, refreshKey]);
  // A fresh read can return the same file version. Only the request identifies when it is safe to edit again.
  const refreshing = loaded !== null && loaded.request !== request;
  return { deck: loaded?.deck ?? null, refreshing, error, notBuilt, open, srcOf };
}

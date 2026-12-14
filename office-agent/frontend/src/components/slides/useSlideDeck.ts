import { useCallback, useEffect, useState } from "react";
import { openThreadFile } from "../../lib/rest";
import { DeckNotBuilt, getSlideDeck, slideImageUrl, type SlideDeck } from "../../lib/slides";

export function useSlideDeck(threadId: string, path: string, refreshKey: string) {
  const [deck, setDeck] = useState<SlideDeck | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notBuilt, setNotBuilt] = useState(false);
  useEffect(() => {
    let live = true;
    getSlideDeck(threadId, path).then(
      (loaded) => {
        if (!live) return;
        setDeck(loaded);
        setNotBuilt(false);
        setError(null);
      },
      (e: unknown) => {
        if (!live) return;
        setDeck(null);
        setNotBuilt(e instanceof DeckNotBuilt);
        setError(e instanceof DeckNotBuilt ? null : e instanceof Error ? e.message : String(e));
      },
    );
    return () => {
      live = false;
    };
  }, [threadId, path, refreshKey]);
  const open = (reveal: boolean) => void openThreadFile(threadId, path, reveal).then((e) => e && setError(e));
  const srcOf = useCallback((i: number) => slideImageUrl(threadId, path, i, refreshKey), [threadId, path, refreshKey]);
  return { deck, error, notBuilt, open, srcOf };
}

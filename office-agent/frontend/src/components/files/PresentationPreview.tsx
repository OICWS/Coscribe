import { filesCopy } from "../../lib/filesCopy";
import { formatNumber } from "../../lib/i18n";
import { useViewerContent } from "../../lib/useOpenFile";
import { useEffect, useState } from "react";
import { getSlideDeck, slideImageUrl, type SlideDeck } from "../../lib/slides";
import { Skeleton, SkeletonBar } from "../Skeleton";

export default function PresentationPreview({ threadId, path, revision }: { threadId: string; path: string; revision: string }) {
  const [deck, setDeck] = useState<SlideDeck>();
  useViewerContent(threadId, path, deck, deck?.fileRevision);
  const [error, setError] = useState(false);
  const [index, setIndex] = useState(0);
  useEffect(() => {
    let active = true;
    void getSlideDeck(threadId, path).then(
      (result) => { if (active) { setDeck(result); setError(false); } },
      () => { if (active) setError(true); },
    );
    return () => { active = false; };
  }, [threadId, path, revision]);
  const count = deck?.slides.length ?? 0;
  const current = Math.min(index, count - 1);
  if (!error && !deck) return <SlideSkeleton />;
  if (error || !count) return <p className="p-4 text-sm text-[var(--muted)]">{error ? filesCopy("presentationError") : filesCopy("noSlides")}</p>;
  return <div className="flex h-full min-h-0 flex-col">
    <div className="flex min-h-0 flex-1 items-center justify-center overflow-auto p-4">
      <img src={slideImageUrl(threadId, path, current, revision)} alt={filesCopy("slide", { number: formatNumber(current + 1) })} className="max-h-full max-w-full object-contain" />
    </div>
    <div className="flex shrink-0 items-center justify-center gap-4 border-t border-[var(--border)] p-2 text-sm">
      <button type="button" className="rounded border border-[var(--border)] px-2 py-1 disabled:opacity-40" disabled={current === 0} onClick={() => setIndex(current - 1)}>{filesCopy("previous")}</button>
      <span aria-live="polite">{filesCopy("slidePosition", { number: formatNumber(current + 1), total: formatNumber(count) })}</span>
      <button type="button" className="rounded border border-[var(--border)] px-2 py-1 disabled:opacity-40" disabled={current === count - 1} onClick={() => setIndex(current + 1)}>{filesCopy("next")}</button>
    </div>
  </div>;
}

/** A slide-shaped block where the first slide will appear, with the counter's place below. */
function SlideSkeleton() {
  return <Skeleton label={filesCopy("slidesLoading")} className="flex h-full min-h-0 flex-col items-center justify-center gap-3 p-4">
    <SkeletonBar className="aspect-[16/9] w-full max-w-[720px]" />
    <SkeletonBar className="h-3 w-16" />
  </Skeleton>;
}

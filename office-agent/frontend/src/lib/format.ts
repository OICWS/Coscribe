import { formatNumber } from "./i18n";
import { chat } from "./chatCopy";
/** Compact "1.2k"/"3.4M" rendering for a raw token count -- shared by
 * ContextRing (context-window ring) and RunStatus (live per-turn
 * counter), both of which render the same state.totalTokens value at
 * different moments. */
export function formatTokenCount(n: number): string {
  const precision = { minimumFractionDigits: 1, maximumFractionDigits: 1 };
  if (n >= 1_000_000) return `${formatNumber(n / 1_000_000, precision)}M`;
  if (n >= 1_000) return `${formatNumber(n / 1_000, precision)}k`;
  return String(n);
}

/** "Xm Ys" (or just "Ys" under a minute) rendering for an elapsed
 * duration in milliseconds -- RunStatus's live turn timer. */
export function formatElapsed(ms: number): string {
  const totalSeconds = Math.max(0, Math.floor(ms / 1000));
  const minutes = Math.floor(totalSeconds / 60);
  const seconds = totalSeconds % 60;
  return minutes > 0 ? chat("minutes", { minutes, seconds }) : chat("seconds", { seconds });
}

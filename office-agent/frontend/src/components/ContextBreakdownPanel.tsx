import { formatNumber } from "../lib/i18n";
import { chat } from "../lib/chatCopy";
import { useEffect, useState } from "react";
import { getContextBreakdown } from "../lib/rest";
import type { ContextBreakdown } from "../types/session";
import { formatTokenCount } from "../lib/format";

/** Fixed categorical order + colors, from this project's dataviz skill's
 * own validated default palette (references/palette.md) -- slots 1-5
 * (blue/orange/aqua/yellow/magenta) assigned in that fixed order, never
 * cycled or reassigned by rank, same rule the skill states for any
 * categorical series. "Autocompact buffer" and "Free space" aren't real
 * *content* categories the way the other five are (nothing was spent on
 * them, they're reserved/unused headroom), so they get neutral/muted
 * tones instead of a 6th/7th saturated hue -- matches the reference
 * screenshot's own visual treatment (those two rows read as distinctly
 * lighter than the colorful "used" ones). */
const CATEGORY_STYLE = {
  messages: "bg-[#2a78d6] dark:bg-[#3987e5]",
  system_tools: "bg-[#eb6834] dark:bg-[#d95926]",
  mcp_tools: "bg-[#1baf7a] dark:bg-[#199e70]",
  system_prompt: "bg-[#eda100] dark:bg-[#c98500]",
  skills: "bg-[#e87ba4] dark:bg-[#d55181]",
  autocompact_buffer: "bg-[var(--border)]",
  free_space: "bg-[var(--card-bg)] border border-[var(--border)]",
};
const styles: Record<string, string> = CATEGORY_STYLE;
const DEFAULT_STYLE = "bg-[var(--muted)]";

function categoryName(category: ContextBreakdown["categories"][number]) {
  return Object.hasOwn(CATEGORY_STYLE, category.key)
    ? chat(category.key as keyof typeof CATEGORY_STYLE)
    : category.label;
}

interface ContextBreakdownPanelProps {
  threadId: string;
  /** Re-fetches whenever this changes -- the caller bumps it each time
   * the popover opens, so the breakdown is never more stale than "since
   * the last time you looked at it," without polling while closed. */
  refreshKey: number;
}

/** The last breakdown read per thread: the popover shows it at once on opening and swaps in the fresh one. */
const lastBreakdown = new Map<string, ContextBreakdown>();

export function ContextBreakdownPanel({ threadId, refreshKey }: ContextBreakdownPanelProps) {
  const [breakdown, setBreakdown] = useState<ContextBreakdown | null>(lastBreakdown.get(threadId) ?? null);
  const [error, setError] = useState(false);

  useEffect(() => {
    let cancelled = false;
    setError(false);
    getContextBreakdown(threadId)
      .then((result) => {
        lastBreakdown.set(threadId, result);
        if (!cancelled) setBreakdown(result);
      })
      .catch(() => {
        if (!cancelled) setError(true);
      });
    return () => {
      cancelled = true;
    };
  }, [threadId, refreshKey]);

  if (error) {
    return <div className="mt-2 border-t border-[var(--border)] pt-2 text-xs text-[var(--muted)]">{chat("loadError")}</div>;
  }
  if (!breakdown) {
    return <div className="mt-2 border-t border-[var(--border)] pt-2 text-xs text-[var(--muted)]">{chat("loading")}</div>;
  }

  const denominator = Math.max(1, breakdown.context_window);

  return (
    <div className="mt-2 border-t border-[var(--border)] pt-2">
      {/* Stacked bar: one segment per category, width proportional to
       * its share of the *whole context window* (not just the used
       * portion), so "free space" visibly reads as free. A 1px gap
       * between segments (the dataviz skill's own spacer rule for
       * adjacent stacked fills) keeps same-ish-width neighbors from
       * reading as one merged block. */}
      <div className="flex h-2 gap-px overflow-hidden rounded-full">
        {breakdown.categories.map((category) => {
          const width = (category.tokens / denominator) * 100;
          if (width <= 0) return null;
          return (
            <div
              key={category.key}
              title={`${categoryName(category)}: ${formatTokenCount(category.tokens)}`}
              className={styles[category.key] ?? DEFAULT_STYLE}
              style={{ width: `${width}%` }}
            />
          );
        })}
      </div>

      <div className="mt-2 grid grid-cols-[10px_minmax(0,1fr)_max-content_max-content] gap-x-2 gap-y-1">
        {breakdown.categories.map((category) => {
          const percent = (category.tokens / denominator) * 100;
          return (
            <div key={category.key} className="col-span-4 grid grid-cols-subgrid items-start">
              <span className={`mt-1 h-2.5 w-2.5 rounded-sm ${styles[category.key] ?? DEFAULT_STYLE}`} />
              <span className="min-w-0 break-words text-[var(--muted)]">{categoryName(category)}</span>
              <span className="text-right tabular-nums">{formatTokenCount(category.tokens)}</span>
              <span className="text-right tabular-nums text-[var(--muted)]">
                {formatNumber(percent / 100, { style: "percent", minimumFractionDigits: 1, maximumFractionDigits: 1 })}
              </span>
            </div>
          );
        })}
      </div>

      {breakdown.total_is_estimated && (
        <div className="mt-2 text-[11px] text-[var(--muted)]">
          {chat("estimated")}
        </div>
      )}
    </div>
  );
}

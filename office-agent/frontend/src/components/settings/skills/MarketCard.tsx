import { type ReactNode, useId } from "react";

export const addIconClass = "absolute right-1 top-4 flex size-8 items-center justify-center rounded-lg bg-[color-mix(in_srgb,var(--fg)_8%,var(--bg))] opacity-0 group-hover:opacity-100 group-focus-within:opacity-100 [@media(hover:none)]:opacity-100";

/** Quick add is a separate action. Opening a card with Enter must never run it. */
export function MarketCard({ cardKey, name, icon, title, description, metadata, badge, extra, action, onOpen }: {
  cardKey: string;
  name?: string;
  icon: ReactNode;
  title: string;
  description: string;
  metadata: string;
  badge?: string;
  extra?: ReactNode;
  action?: ReactNode;
  onOpen: () => void;
}) {
  const details = useId();
  return (
    <div data-plugin-key={cardKey} className="group relative -mx-3 min-w-0 rounded-xl hover:bg-[var(--card-bg)] focus-within:bg-[var(--card-bg)]
      after:pointer-events-none after:absolute after:inset-x-3 after:bottom-0 after:left-[66px] after:border-b after:border-[var(--border)]
      @max-sm:mx-0 @max-sm:after:left-11 @max-sm:after:right-0">
      <button type="button" aria-label={name} aria-describedby={name ? details : undefined} onClick={onOpen}
        className="flex w-full min-w-0 items-start gap-5 rounded-xl px-3 py-4 text-left @max-sm:gap-3 @max-sm:px-0">
        <span className="mt-1 shrink-0 [&>*]:size-[34px] @max-sm:[&>*]:size-8">{icon}</span>
        <span className="min-w-0 flex-1 pr-8">
          <span className="block truncate text-[17px] font-medium leading-6 @max-sm:text-[15px]" title={title}>{title}</span>
          <span className="mt-0.5 block truncate text-base text-[var(--muted)] @max-sm:text-sm" title={description}>{description}</span>
          <span id={details} className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-[15px] text-[var(--muted)] @max-sm:text-[13px]">
            <span title={metadata} className="max-w-full truncate @max-sm:line-clamp-3 @max-sm:whitespace-normal @max-sm:[overflow-wrap:anywhere]">{metadata}</span>
            {badge && <span className="rounded-full bg-[var(--card-bg)] px-2 py-0.5 text-xs">{badge}</span>}
          </span>
          {extra}
        </span>
      </button>
      {action}
    </div>
  );
}

import type { ReactNode } from "react";
import { secondaryButtonClass } from "../SettingRow";
import { sk } from "../../../lib/skillsCopy";

export function PluginRow({ rowKey, title, icon, metadata, badge, status, attention, actions, onOpen, onSetup }: {
  rowKey: string;
  title: string;
  icon: ReactNode;
  metadata: string;
  badge?: string;
  status?: ReactNode;
  attention?: ReactNode;
  actions?: ReactNode;
  onOpen: () => void;
  onSetup?: () => void;
}) {
  return (
    <div data-plugin-key={rowKey} className="relative -mx-3 flex items-center rounded-xl px-3 hover:bg-[var(--card-bg)] has-[:focus-visible]:bg-[var(--card-bg)]
      after:pointer-events-none after:absolute after:bottom-0 after:left-[66px] after:right-3 after:border-b after:border-[var(--border)] last:after:hidden
      @max-sm:mx-0 @max-sm:flex-wrap @max-sm:px-0 @max-sm:after:left-11 @max-sm:after:right-0 @max-[13rem]:after:left-0">
      <button type="button" aria-label={sk("open", { name: title })} onClick={onOpen}
        className="flex min-w-0 flex-1 flex-wrap items-center gap-x-5 gap-y-1 rounded-lg py-4 text-left @max-sm:basis-[calc(100%-2.25rem)] @max-sm:gap-x-3 @max-sm:py-3">
        <span className="flex w-[34px] shrink-0 justify-center [&>*]:size-[34px] @max-sm:w-8 @max-sm:[&>*]:size-8 @max-[13rem]:hidden">{icon}</span>
        <span className="min-w-0 flex-1 basis-20">
          <span className="flex flex-wrap items-center gap-x-2 gap-y-1">
            <span className="min-w-0 truncate text-[17px] font-medium leading-6 @max-sm:text-[15px]" title={title}>{title}</span>
            {attention && <span className="rounded-full bg-[color-mix(in_srgb,var(--warning)_12%,transparent)] px-2 py-0.5 text-xs font-medium text-[color-mix(in_srgb,var(--warning)_65%,var(--fg))] [&>span]:text-xs [&>span]:text-inherit">
              {attention}
            </span>}
          </span>
          <span className="block truncate text-[15px] leading-[22px] text-[var(--muted)] @max-sm:line-clamp-4 @max-sm:whitespace-normal @max-sm:text-[13px] @max-sm:leading-5 @max-sm:[overflow-wrap:anywhere]" title={metadata}>
            {badge && <><span className="rounded-full bg-[var(--card-bg)] px-2 py-0.5 text-[13px] font-medium @max-sm:text-xs">{badge}</span> · </>}{metadata}
          </span>
        </span>
        {status && <span className="ml-auto max-w-full text-sm text-[var(--muted)]">{status}</span>}
      </button>
      {onSetup && <button type="button" data-plugin-secondary="" aria-label={sk("finishSetupFor", { name: title })} onClick={onSetup}
        className={`${secondaryButtonClass} mx-1 shrink-0 @max-sm:order-last @max-sm:mb-3 @max-sm:ml-11 @max-[13rem]:ml-0`}>
        {sk("finishSetup")}
      </button>}
      {actions}
    </div>
  );
}

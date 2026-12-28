import type { ReactNode } from "react";
import { sk } from "../../../lib/skillsCopy";

export function PluginRow({ title, icon, metadata, badge, status, actions, onOpen }: {
  title: string;
  icon: ReactNode;
  metadata: string;
  badge?: string;
  status?: ReactNode;
  actions?: ReactNode;
  onOpen: () => void;
}) {
  return (
    <div className="relative flex items-center after:absolute after:inset-x-0 after:bottom-0 after:left-12 after:border-b after:border-[var(--border)] last:after:hidden">
      <div className="my-0.5 flex min-w-0 flex-1 items-center rounded-lg pr-1 hover:bg-[var(--card-bg)] focus-within:bg-[var(--card-bg)]">
        <button type="button" aria-label={sk("open", { name: title })} onClick={onOpen}
          className="flex min-w-0 flex-1 flex-wrap items-center gap-x-3 gap-y-1 rounded-lg py-3 text-left">
          <span className="flex w-9 shrink-0 justify-center">{icon}</span>
          <span className="min-w-0 flex-1 basis-20">
            <span className="block truncate text-[15px] font-medium" title={title}>{title}</span>
            <span className="block truncate text-[13px] text-[var(--muted)]" title={metadata}>{badge && <><span className="rounded-full bg-[var(--card-bg)] px-2 py-0.5 text-xs">{badge}</span> · </>}{metadata}</span>
          </span>
          {status && <span className="ml-auto max-w-full text-[13px] text-[var(--muted)]">{status}</span>}
        </button>
        {actions}
      </div>
    </div>
  );
}

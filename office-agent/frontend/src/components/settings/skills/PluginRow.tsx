import type { ReactNode } from "react";
import { sk } from "../../../lib/skillsCopy";

export function PluginRow({ title, icon, metadata, status, actions, onOpen }: {
  title: string;
  icon: ReactNode;
  metadata: string;
  status?: ReactNode;
  actions?: ReactNode;
  onOpen: () => void;
}) {
  return (
    <div className="flex items-center border-b border-[var(--border)] last:border-b-0">
      <div className="my-0.5 flex min-w-0 flex-1 items-center rounded-lg pr-1 hover:bg-[var(--card-bg)] focus-within:bg-[var(--card-bg)]">
        <button type="button" aria-label={sk("open", { name: title })} onClick={onOpen}
          className="flex min-w-0 flex-1 flex-wrap items-center gap-x-3 gap-y-1 rounded-lg px-2 py-2.5 text-left">
          {icon}
          <span className="min-w-0 flex-1 basis-20">
            <span className="block truncate text-[15px] font-medium" title={title}>{title}</span>
            <span className="block truncate text-[13px] text-[var(--muted)]" title={metadata}>{metadata}</span>
          </span>
          {status && <span className="ml-auto max-w-full text-[13px] text-[var(--muted)]">{status}</span>}
        </button>
        {actions}
      </div>
    </div>
  );
}

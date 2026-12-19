import type { saveNotice } from "../lib/saveNotice";

export function SaveNoticeLine({ notice, label }: { notice: ReturnType<typeof saveNotice> | null; label: string }) {
  if (!notice) return null;
  return (
    <span role="status" aria-label={label} title={notice.detail} className="flex min-w-0 gap-2 text-xs leading-4 text-[var(--muted)]">
      <span className="truncate">{notice.summary}</span>
      {notice.warning && <span className="max-w-[60%] shrink-0 truncate text-[var(--warning)]">{notice.warning}</span>}
    </span>
  );
}

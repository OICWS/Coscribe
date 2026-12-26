import type { documentNotice } from "../lib/saveNotice";

export function SaveNoticeLine({ notice, label }: { notice: ReturnType<typeof documentNotice>; label: string }) {
  if (!notice) return null;
  return <span role="status" aria-label={label} title={notice.detail} className="flex min-w-0 flex-wrap gap-x-2 text-xs leading-4 text-[var(--muted)]">
    <span className="truncate">{notice.summary}</span>
    {notice.warnings.map((text) => <span key={text} className="line-clamp-2 wrap-anywhere text-[var(--warning)]">{text}</span>)}
  </span>;
}

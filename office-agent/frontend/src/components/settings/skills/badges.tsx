import { SkillIcon } from "../../icons";

export function SkillBadge({ large }: { large?: boolean }) {
  return (
    <div
      className={`flex shrink-0 items-center justify-center rounded-xl border border-[var(--border)] bg-[color-mix(in_srgb,var(--card-bg)_45%,var(--bg))] text-[color-mix(in_srgb,var(--fg)_70%,var(--bg))] ${
        large ? "h-14 w-14 @max-[14rem]:hidden" : "h-7 w-7 rounded-lg"
      }`}
    >
      <SkillIcon className={large ? "h-6 w-6" : "h-4 w-4"} />
    </div>
  );
}

export function CountBadge({ count }: { count: number }) {
  return (
    <span className="rounded-full bg-[var(--card-bg)] px-2 py-0.5 text-xs tabular-nums text-[var(--muted)]">{count}</span>
  );
}

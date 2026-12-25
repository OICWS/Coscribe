import { useEffect, useId, useState } from "react";
import { chat } from "../../lib/chatCopy";
import { getContextBreakdown, setContextCompact } from "../../lib/contextUsage";
import { formatNumber } from "../../lib/i18n";
import type { ContextBreakdown, ContextBreakdownCategory } from "../../types/session";
import { ChevronRightIcon } from "../icons";
import { SelectMenu } from "../SelectMenu";
import { ListSkeleton } from "../Skeleton";

const colors = {
  messages: "bg-[#2a78d6] dark:bg-[#3987e5]",
  system_tools: "bg-[#eb6834] dark:bg-[#d95926]",
  mcp_tools: "bg-[#1baf7a] dark:bg-[#199e70]",
  system_prompt: "bg-[#eda100] dark:bg-[#c98500]",
  skills: "bg-[#e87ba4] dark:bg-[#d55181]",
  memory_files: "bg-[var(--muted)]",
  autocompact_buffer: "bg-[var(--border)]",
  free_space: "bg-[var(--card-bg)]",
  mcp_tools_deferred: "bg-[var(--border)]",
  system_tools_deferred: "bg-[var(--border)]",
};
type Group = ContextBreakdown["groups"][number];

function label(key: string, fallback = key) {
  return Object.hasOwn(colors, key) ? chat(key as keyof typeof colors) : fallback;
}

function color(key: string) {
  return Object.hasOwn(colors, key) ? colors[key as keyof typeof colors] : "bg-[var(--muted)]";
}

function amount(n: number) {
  const scale = n >= 1_000_000 ? 1_000_000 : n >= 1_000 ? 1_000 : 1;
  return formatNumber(n / scale, { maximumFractionDigits: 1 }) + (scale === 1 ? "" : scale === 1_000 ? "K" : "M");
}

function CompactAt({ data, onChange, saving }: {
  data: ContextBreakdown;
  onChange: (value: number | null) => void;
  saving: boolean;
}) {
  const { compact_at, compact_auto, compact_percent, context_window, total_tokens } = data;
  const earlier = [80, 60, 40, 30].filter(percent => Math.floor(context_window * percent / 100) < compact_auto);
  if (compact_percent != null && !earlier.includes(compact_percent)) earlier.unshift(compact_percent);
  const options = [
    { value: 0, label: chat("compactAuto", { amount: amount(compact_auto) }) },
    ...earlier.map(value => ({
      value,
      label: amount(value === compact_percent ? compact_at : Math.floor(context_window * value / 100)),
    })),
  ];
  return (
    <>
      <div className="mt-1.5 flex flex-wrap items-center justify-between">
        <span>{chat("compactAt")}</span>
        <SelectMenu
          ariaLabel={chat("compactAt")}
          value={compact_percent ?? 0}
          options={options}
          disabled={saving || options.length < 2}
          onChange={value => onChange(value || null)}
          triggerClassName="h-6! px-1! text-[13.25px]!"
        />
      </div>
      <p className="mt-1 mb-1.5 text-[var(--muted)] leading-[17px]">
        {compact_percent == null ? chat("compactHint") :
          chat("compactRemaining", { amount: amount(Math.max(0, compact_at - total_tokens)) })}
      </p>
    </>
  );
}

function BreakdownRows({ data, onFile }: {
  data: ContextBreakdown;
  onFile?: (file: string, revision?: string) => void;
}) {
  const id = useId();
  const groups = (data.groups ?? []).filter(group => group.items.length);
  const hasMemoryFiles = groups.some(group => group.key === "memory_files");
  const windowSize = Math.max(1, data.context_window);
  const jump = (key: string) => {
    const group = document.getElementById(id + key) as HTMLDetailsElement;
    group.open = true;
    group.querySelector("summary")?.focus({ preventScroll: true });
    group.scrollIntoView({ block: "nearest" });
  };
  const row = ({ key, tokens, label: fallback }: ContextBreakdownCategory, deferred = false) => (
    <div key={key} className={`col-span-4 grid min-h-6 grid-cols-subgrid items-center ${key === "free_space" && hasMemoryFiles ? "mt-2" : ""}`}>
      <span className={`size-2.5 rounded-xs ${color(key)}`} />
      {groups.some(group => group.key === key)
        ? <button type="button" className="justify-self-start text-left underline decoration-dotted underline-offset-3 hover:text-[var(--fg)]" onClick={() => jump(key)}>{label(key, fallback)}</button>
        : <span>{label(key, fallback)}</span>}
      <span className="text-right">{amount(tokens)}</span>
      <span className="text-right text-[var(--fg)]">
        {deferred ? "—" : formatNumber(tokens / windowSize, { style: "percent", minimumFractionDigits: 1, maximumFractionDigits: 1 })}
      </span>
    </div>
  );
  return (
    <div className="text-[var(--muted)]">
      <div className="grid grid-cols-[10px_minmax(0,1fr)_max-content_max-content] gap-x-3.5">
        {data.categories.map(category => row(category))}
        {groups.filter(group => group.deferred).map(({ key, items }) =>
          row({ key, label: key, tokens: items.reduce((total, item) => total + item.tokens, 0) }, true))}
      </div>
      <div className="mt-1.5">
        {groups.map(group => <GroupDetails key={group.key} id={id + group.key} group={group} onFile={onFile} />)}
      </div>
    </div>
  );
}

function GroupDetails({ group, id, onFile }: { group: Group; id: string; onFile?: (file: string, revision?: string) => void }) {
  return (
    <details id={id} className="group">
      <summary className="-mx-1.5 flex min-h-6 cursor-pointer list-none items-center gap-2.5 rounded-md px-1.5 hover:bg-[var(--card-bg)]">
        <ChevronRightIcon className="size-3.5 shrink-0 group-open:rotate-90" />
        <span>{label(group.key)}</span>
        <span className="ml-auto">{formatNumber(group.items.length)}</span>
      </summary>
      {group.deferred && <p className="py-1 pl-6 text-xs">{chat("deferredHint")}</p>}
      {!onFile && group.key === "memory_files" && group.items.some(item => item.file) && <p className="py-1 pl-6 text-xs">{chat("memoryReferenceWait")}</p>}
      {group.items.map(({ name, tokens, file, revision }, i) => (
        <div key={i} className="flex items-baseline justify-between gap-2 py-0.5 pl-6 [overflow-wrap:anywhere]">
          {group.key === "memory_files" && file
            ? <button type="button" disabled={!onFile} className="text-left underline underline-offset-2 disabled:opacity-60" onClick={() => onFile?.(file, revision)}>{name}</button>
            : <span>{name}</span>}
          <span className="shrink-0">{amount(tokens)}</span>
        </div>
      ))}
    </details>
  );
}

interface PanelProps {
  threadId: string;
  cacheStats: { cacheReadTokens: number; inputTokens: number; hitRate: number } | null;
  onClose: () => void;
  onMemoryFile?: (file: string, revision?: string) => void;
}

export function ContextBreakdownPanel({ threadId, cacheStats, onClose, onMemoryFile }: PanelProps) {
  const [data, setData] = useState<ContextBreakdown | null>(null);
  const [error, setError] = useState<"loadError" | "compactBusy" | "compactFailed" | null>(null);
  const [saving, setSaving] = useState(false);

  // The panel mounts on demand. A previous model's snapshot can have the same thread id.
  useEffect(() => {
    let active = true;
    getContextBreakdown(threadId)
      .then(result => { if (active) setData(result); })
      .catch(() => { if (active) setError("loadError"); });
    return () => { active = false; };
  }, [threadId]);

  async function change(percent: number | null) {
    setSaving(true);
    setError(null);
    try {
      const result = await setContextCompact(threadId, percent);
      if (result === "busy") setError("compactBusy");
      else setData(result);
    } catch {
      setError("compactFailed");
    } finally {
      setSaving(false);
    }
  }

  function openFile(file: string, revision?: string) {
    if (!onMemoryFile) return;
    onClose();
    onMemoryFile(file, revision);
  }

  if (error === "loadError") return <p role="alert">{chat(error)}</p>;
  if (!data) return <ListSkeleton label={chat("loading")} rows={8} />;
  const windowSize = Math.max(1, data.context_window);
  const percent = formatNumber(data.total_tokens / windowSize, { style: "percent" });
  const cache = data.cache_read_tokens != null && data.input_tokens && data.cache_hit_rate != null
    ? { cacheReadTokens: data.cache_read_tokens, inputTokens: data.input_tokens, hitRate: data.cache_hit_rate }
    : data.has_usage == null ? cacheStats : null;

  return (
    <>
      <h2 className="mb-3.5 text-[14.5px] font-medium">{chat("contextTitle")}</h2>
      <div className="flex items-center justify-between gap-2 text-sm">
        <span>{chat("used", { percent })}</span>
        <span className="text-[var(--muted)]">{data.total_is_estimated && "≈ "}{amount(data.total_tokens)} / {amount(data.context_window)}</span>
      </div>
      <div className="mt-1 flex h-1 overflow-hidden rounded-full bg-[var(--card-bg)]">
        {data.categories.filter(c => c.tokens > 0 && c.key !== "free_space").map(c => (
          <span key={c.key} className={`rounded-[1px] ${color(c.key)}`} style={{ width: `${c.tokens / windowSize * 100}%` }} />
        ))}
      </div>
      {data.compact_auto != null && <CompactAt data={data} saving={saving} onChange={change} />}
      {error && <p role="alert" className="mb-2 text-[var(--danger)]">{chat(error)}</p>}
      <BreakdownRows data={data} onFile={onMemoryFile ? openFile : undefined} />
      {cache && (
        <div className="mt-1.5 flex flex-wrap justify-between text-[var(--muted)]">
          <span title={chat("lastCall")}>{chat("cache")}</span>
          <span>{amount(cache.cacheReadTokens)} / {amount(cache.inputTokens)} ({formatNumber(cache.hitRate, { style: "percent" })})</span>
        </div>
      )}
      <p className="mt-2 text-xs text-[var(--muted)]">{chat(data.total_is_estimated ? "contextEstimate" : "categoryEstimate")}</p>
    </>
  );
}

import { ws } from "../../lib/workspacesCopy";
import { formatDate } from "../../lib/i18n";
import { pv } from "../../lib/privacyCopy";
import { useEffect, useState } from "react";
import { goToThread } from "../../lib/nav";
import { getActivity, getScheduledTasks, getThreads } from "../../lib/rest";
import type { ActivityEntry, ActivityPage } from "../../types/activity";
import { CheckCircleIcon, ChevronRightIcon, DownloadIcon, XCircleIcon } from "../icons";
import { SelectMenu } from "../SelectMenu";
import { secondaryButtonClass, SettingsSection } from "./SettingRow";

function useActivity() {
  const [thread, setThread] = useState("");
  const [before, setBefore] = useState<number | null>(null);
  const [page, setPage] = useState<ActivityPage | null>(null);
  const [status, setStatus] = useState<"loading" | "ready" | "error">("loading");
  const [attempt, retry] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    setStatus("loading");
    getActivity(thread, before, controller.signal).then((result) => {
      if (controller.signal.aborted) return;
      setPage((old) => before === null || !old ? result : { ...result, entries: old.entries.concat(result.entries) });
      setStatus("ready");
    }, () => {
      if (!controller.signal.aborted) setStatus("error");
    });
    return () => controller.abort();
  }, [thread, before, attempt]);

  const filter = (id: string) => {
    if (id === thread) return;
    setThread(id);
    setBefore(null);
    setPage(null);
  };
  return { page, status, thread, filter, more: () => setBefore(page?.next_before ?? null), retry: () => retry(attempt + 1) };
}

function ActivityRow({ entry, chat, onNavigate }: { entry: ActivityEntry; chat?: string; onNavigate: () => void }) {
  const [expanded, setExpanded] = useState(false);
  const approved = entry.decision === "approve";
  const Icon = approved ? CheckCircleIcon : XCircleIcon;
  const time = new Date(entry.timestamp);
  return (
    <li className="py-4 text-sm">
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
        <h3 className="min-w-0 break-all text-[15px] font-medium">{entry.tool_name}</h3>
        <span className={`inline-flex items-center gap-1.5 text-[13px] font-medium ${approved ? "text-[var(--success)]" : "text-[var(--danger)]"}`}>
          <Icon className="h-4 w-4" />{approved ? pv("approved") : pv("rejected")}
        </span>
      </div>
      <div className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1">
        {entry.reason_text}
        <code className="rounded bg-[var(--card-bg)] px-1.5 py-0.5 text-xs text-[var(--muted)] [overflow-wrap:anywhere]">{entry.reason}</code>
      </div>
      <div className="mt-2 flex items-center gap-2 text-[13px] text-[var(--muted)]">
        <time className="shrink-0 tabular-nums" dateTime={entry.timestamp}>{formatDate(time, { dateStyle: "medium", timeStyle: "medium" })}</time>
        <span aria-hidden="true">·</span>
        {chat ? (
          <a className="min-w-0 truncate text-[var(--accent-ink)] hover:underline" title={chat} href={`?thread=${encodeURIComponent(entry.thread_id)}`}
            onClick={(event) => {
              if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
              event.preventDefault();
              onNavigate();
              goToThread(entry.thread_id);
            }}>{chat}</a>
        ) : <span className="truncate">{entry.thread_id || pv("settings")}</span>}
      </div>
      <details className="group mt-2" onToggle={(event) => setExpanded(event.currentTarget.open)}>
        <summary className="flex w-fit cursor-pointer list-none items-center gap-1 text-[13px] text-[var(--muted)] hover:text-[var(--fg)]">
          <ChevronRightIcon className="h-3.5 w-3.5 group-open:rotate-90" />{pv("arguments")}
        </summary>
        {entry.detail && <p className="mt-2 [overflow-wrap:anywhere]">{entry.detail}</p>}
        {expanded && <pre className="mt-2 max-h-60 overflow-auto whitespace-pre-wrap rounded-lg bg-[var(--card-bg)] p-3 text-xs leading-5 [overflow-wrap:anywhere]">{JSON.stringify(entry.arguments, null, 2)}</pre>}
      </details>
    </li>
  );
}

/** A conversation's name, or a scheduled run kept as its parts so its date is formatted in the
 * current language when shown, not when the list loaded. */
type ChatTitle = string | { task: string; startedAt: string };

function chatLabel(title: ChatTitle): string {
  if (typeof title === "string") return title;
  return `${title.task} · ${formatDate(new Date(title.startedAt), { dateStyle: "short", timeStyle: "medium" })}`;
}

export function ActivityTab({ onNavigate }: { onNavigate: () => void }) {
  const { page, status, thread, filter, more, retry } = useActivity();
  const [chats, setChats] = useState(new Map<string, ChatTitle>());
  useEffect(() => {
    // The sidebar excludes conversations started by a scheduled task.
    void Promise.all([getThreads().catch(() => []), getScheduledTasks().catch(() => [])]).then(([threads, tasks]) => {
      const titles = new Map<string, ChatTitle>(threads.map((t) => [t.thread_id, t.preview || t.thread_id]));
      for (const task of tasks) {
        for (const run of task.runs) titles.set(run.thread_id, { task: task.name, startedAt: run.started_at });
      }
      setChats(titles);
    });
  }, []);
  const choices = new Map(Array.from(chats, ([id, title]) => [id, chatLabel(title)]));
  for (const { thread_id: id } of page?.entries ?? []) if (id && !choices.has(id)) choices.set(id, id);
  if (thread && !choices.has(thread)) choices.set(thread, thread);

  return (
    <SettingsSection title={pv("activity")} description={pv("activityHint")}>
      <div className="my-4 flex flex-wrap items-center justify-between gap-3">
        <SelectMenu ariaLabel={ws("filter")} variant="field" className="w-64 max-w-full" value={thread} onChange={filter}
          options={[{ value: "", label: pv("all") }, ...Array.from(choices, ([value, label]) => ({ value, label }))]} />
        {page?.has_file && (
          <a href="/api/settings/activity/file" download="audit.jsonl" className={`${secondaryButtonClass} inline-flex items-center gap-2`}>
            <DownloadIcon className="h-4 w-4" />{pv("open")}
          </a>
        )}
      </div>
      <ul aria-label={pv("activity")} className="divide-y divide-[var(--border)] border-t border-[var(--border)]">
        {page?.entries.map((entry, i) => <ActivityRow key={i} entry={entry} chat={chats.has(entry.thread_id) ? chatLabel(chats.get(entry.thread_id)!) : undefined} onNavigate={onNavigate} />)}
      </ul>
      {status === "loading" && <p role="status" className="py-4 text-sm text-[var(--muted)]">{pv("loadingActivity")}</p>}
      {status === "error" && <p role="alert" className="py-4 text-sm">{pv("failed")} <button className="underline" onClick={retry}>{pv("retry")}</button></p>}
      {page?.entries.length === 0 && <p className="py-6 text-sm text-[var(--muted)]">{thread ? pv("emptyChat") : pv("empty")}</p>}
      {status === "ready" && page?.next_before != null && <button className={secondaryButtonClass} onClick={more}>{pv("older")}</button>}
    </SettingsSection>
  );
}

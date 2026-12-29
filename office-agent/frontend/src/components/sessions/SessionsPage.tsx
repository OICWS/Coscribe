import { navCopy, type NavigationKey } from "../../lib/navigationCopy";
import { useEffect, useState } from "react";
import { ListSkeleton } from "../Skeleton";
import { goToThread, startNewThread } from "../../lib/nav";
import { getEnvironments } from "../../lib/rest";
import { listSessions, timeAgo, type SessionTab } from "../../lib/sessionList";
import { threadLabel } from "../../lib/threadStatus";
import type { ThreadSummary } from "../../types/session";
import { DEFAULT_ENVIRONMENT } from "../EnvironmentDialog";
import { SearchIcon } from "../icons";
import { ChatSearchResults } from "./ChatSearchResults";

const TABS: { value: SessionTab; label: NavigationKey }[] = [
  { value: "active", label: "active" },
  { value: "archived", label: "archived" },
];

const toolButton = "flex h-9 w-9 items-center justify-center rounded-lg text-[var(--fg)] hover:bg-[var(--card-bg)]";

/** Every session as one list, opened from the sidebar's "View all": its title, the environment it
 * works in and when it last changed. */
export function SessionsPage({ threads, workspaceId }: { threads: ThreadSummary[] | null; workspaceId: string | null }) {
  const [allWorkspaces, setAllWorkspaces] = useState(false);
  const [tab, setTab] = useState<SessionTab>("active");
  const [searching, setSearching] = useState(false);
  const [query, setQuery] = useState("");
  const [names, setNames] = useState<Record<string, string>>({});
  // Re-rendered each minute so "8 minutes ago" keeps counting while the page stays open.
  const [now, setNow] = useState(Date.now);

  useEffect(() => {
    getEnvironments()
      .then(({ environments }) => setNames(Object.fromEntries(environments.map((e) => [e.id, e.name]))))
      .catch(() => undefined);
    const timer = window.setInterval(() => setNow(Date.now()), 60_000);
    return () => window.clearInterval(timer);
  }, []);

  const environmentName = (id: string) => names[id] ?? (id === DEFAULT_ENVIRONMENT ? navCopy("default") : id);
  const within = allWorkspaces ? null : workspaceId;
  const shown = listSessions(threads ?? [], tab, query, environmentName, within);
  const closeSearch = () => {
    setSearching(false);
    setQuery("");
  };

  return (
    <div className="min-h-0 flex-1 overflow-y-auto">
      <div className="mx-auto w-full max-w-[1180px] px-8 pb-16 pt-6">
        <h1 className="text-[34px] font-normal leading-tight [&:lang(en)]:font-[Georgia,'Times_New_Roman',serif]">
          {navCopy("sessions")}
        </h1>
        <div className="mt-6 flex items-center justify-between gap-4">
          <div role="tablist" className="flex gap-1">
            {TABS.map(({ value, label }) => (
              <button
                key={value}
                type="button"
                role="tab"
                aria-selected={tab === value}
                className={`rounded-lg px-3 py-1.5 text-[15px] ${tab === value ? "bg-[var(--card-bg)] text-[var(--fg)]" : "text-[var(--muted)] hover:text-[var(--fg)]"}`}
                onClick={() => setTab(value)}
              >
                {navCopy(label)}
              </button>
            ))}
          </div>
          <div className="flex items-center gap-2">
            {searching && (
              <input
                autoFocus
                aria-label={navCopy("searchSessions")}
                placeholder={navCopy("searchSessions")}
                value={query}
                className="h-9 w-56 rounded-lg border border-[var(--border)] bg-[var(--field-bg)] px-3 text-sm outline-none focus:border-[var(--focus)]"
                onChange={(e) => setQuery(e.target.value)}
                onKeyDown={(e) => e.key === "Escape" && closeSearch()}
              />
            )}
            <button
              type="button"
              title={navCopy("search")}
              aria-label={navCopy("search")}
              aria-pressed={searching}
              className={toolButton}
              onClick={() => (searching ? closeSearch() : setSearching(true))}
            >
              <SearchIcon className="h-[18px] w-[18px]" />
            </button>
            <button
              type="button"
              className="h-9 rounded-lg bg-[var(--primary)] px-3 text-[15px] font-medium text-[var(--primary-fg)] hover:opacity-90"
              onClick={startNewThread}
            >
              {navCopy("newSession")}
            </button>
          </div>
        </div>
        {workspaceId && <WorkspaceFilter name={environmentName(workspaceId)} all={allWorkspaces} onChange={setAllWorkspaces} />}
        {threads === null ? <ListSkeleton label={navCopy("loadingSessions")} rows={8} className="mt-6" /> : (
        <div className="mt-6" role="list" aria-label={navCopy("sessions")}>
          {shown.length === 0 && !query.trim() && (
            <p className="px-1 py-6 text-sm text-[var(--muted)]">
              {tab === "archived" ? navCopy("nothingArchived") : navCopy("noSessions")}
            </p>
          )}
          {shown.map((thread) => (
            <SessionRow key={thread.thread_id} thread={thread} environment={environmentName(thread.environment)} now={now} />
          ))}
        </div>
        )}
        {threads !== null && query.trim() && (
          <ChatSearchResults query={query} threads={threads.filter((t) => within === null || t.environment === within)} named={shown.length > 0} />
        )}
      </div>
    </div>
  );
}

function WorkspaceFilter({ name, all, onChange }: { name: string; all: boolean; onChange: (all: boolean) => void }) {
  const button = "rounded-lg px-3 py-1.5 text-sm text-[var(--muted)] hover:bg-[var(--card-bg)] aria-pressed:bg-[var(--card-bg)] aria-pressed:text-[var(--fg)]";
  return (
    <div className="mt-4 flex flex-wrap gap-1" role="group" aria-label={navCopy("workspaceFilter")}>
      <button type="button" className={button} aria-pressed={!all} onClick={() => onChange(false)}>{name}</button>
      <button type="button" className={button} aria-pressed={all} onClick={() => onChange(true)}>{navCopy("allWorkspaces")}</button>
    </div>
  );
}

function SessionRow({ thread, environment, now }: { thread: ThreadSummary; environment: string; now: number }) {
  const title = threadLabel(thread);
  return (
    <button
      type="button"
      role="listitem"
      data-testid="session-row"
      className="grid w-full grid-cols-[minmax(0,1fr)_5rem_5rem_6rem] items-center gap-2 border-b border-[var(--border)] px-1 py-4 text-left last:border-b-0 hover:bg-[var(--card-bg)] sm:grid-cols-[minmax(0,1fr)_9rem_9rem_8rem] sm:gap-4"
      onClick={() => goToThread(thread.thread_id)}
    >
      <span className="min-w-0 truncate text-[15px]" title={title}>{title}</span>
      <span className="min-w-0 truncate text-[13px] text-[var(--muted)]" title={thread.group ?? undefined}>{thread.group}</span>
      <span className="min-w-0 truncate text-[13px] text-[var(--muted)]" title={environment}>{environment}</span>
      <span className="min-w-0 truncate text-right text-[15px] text-[var(--muted)]">{timeAgo(thread.updated_at, now)}</span>
    </button>
  );
}

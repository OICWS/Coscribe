import { useEffect, useState } from "react";
import { formatDate, formatNumber } from "../../lib/i18n";
import { goToThread } from "../../lib/nav";
import { navCopy } from "../../lib/navigationCopy";
import { sendForResult } from "../../lib/rest";
import { threadLabel } from "../../lib/threadStatus";
import type { ThreadSummary } from "../../types/session";
import { ListSkeleton } from "../Skeleton";

interface ChatMatch {
  thread_id: string;
  before: string;
  match: string;
  after: string;
}

/** `unreadable` counts the damaged chats left out; `more` says that older chats match too. */
interface ChatMatches {
  results: ChatMatch[];
  unreadable: number;
  more: boolean;
}

const TYPING_PAUSE_MS = 300;

/** The chats that say `query`, or null while that is not known. Matches stay until the next
 * answer, so typing on doesn't empty the list at each key; "nothing found" doesn't. */
function useChatSearch(query: string, threads: ThreadSummary[]): ChatMatches | { error: string } | null {
  const [answer, setAnswer] = useState<{ query: string; result: ChatMatches | { error: string } } | null>(null);
  // A chat that got a new reply, or went, is looked through again.
  const listed = JSON.stringify(threads.map((t) => [t.thread_id, t.updated_at]).sort());
  useEffect(() => {
    let current = true;
    const timer = window.setTimeout(() => {
      const thread_ids = (JSON.parse(listed) as [string, string][]).map(([id]) => id);
      void sendForResult<ChatMatches>("/api/threads/search", "POST", { query, thread_ids }).then((result) => current && setAnswer({ query, result }));
    }, TYPING_PAUSE_MS);
    return () => {
      current = false;
      window.clearTimeout(timer);
    };
  }, [query, listed]);
  if (answer === null) return null;
  const { result } = answer;
  return answer.query === query || ("results" in result && result.results.length > 0) ? result : null;
}

/** Below the sessions whose names match a search: those that say it, or hold a file named so. */
export function ChatSearchResults({ query, threads, named }: {
  query: string;
  /** Where to look, archived ones included when the list's own filter allows them. */
  threads: ThreadSummary[];
  /** Whether the list above has a match, so that this part doesn't say nothing was found. */
  named: boolean;
}) {
  const answer = useChatSearch(query.trim(), threads);
  const byId = new Map(threads.map((t) => [t.thread_id, t]));
  const failed = answer !== null && "error" in answer;
  const shown = answer === null || failed ? [] : answer.results.filter((r) => byId.has(r.thread_id));
  const note = "px-2 py-1 text-xs text-[var(--muted)]";

  return (
    <section aria-label={navCopy("inMessages")} data-testid="chat-search" className="mt-3 flex min-w-0 flex-col gap-0.5">
      <h2 className="px-2 text-xs font-medium tracking-wide text-[var(--muted)]">{navCopy("inMessages")}</h2>
      {answer === null && <ListSkeleton label={navCopy("searchingMessages")} rows={3} />}
      {failed && <p role="status" className={note}>{navCopy("searchFailed")}</p>}
      {answer !== null && !failed && shown.length === 0 && (
        <p role="status" className={note}>{navCopy(named ? "noMessageMatches" : "nothingFound")}</p>
      )}
      {shown.map((r) => <MatchRow key={r.thread_id} thread={byId.get(r.thread_id)!} match={r} />)}
      {answer !== null && !failed && answer.more && <p className={note}>{navCopy("newestMatches", { amount: formatNumber(shown.length) })}</p>}
      {answer !== null && !failed && answer.unreadable > 0 && (
        <p role="status" className={note}>{navCopy("skippedChats", { count: answer.unreadable })}</p>
      )}
    </section>
  );
}

function MatchRow({ thread, match }: { thread: ThreadSummary; match: ChatMatch }) {
  return (
    <button
      type="button"
      data-testid="chat-match"
      className="flex w-full min-w-0 flex-col gap-0.5 rounded-md px-2 py-1.5 text-left hover:bg-[var(--card-bg)]"
      onClick={() => goToThread(thread.thread_id)}
    >
      <span className="flex w-full min-w-0 items-baseline gap-2">
        <span className="min-w-0 flex-1 truncate text-sm">{threadLabel(thread)}</span>
        {thread.archived && <span className="shrink-0 rounded border border-[var(--border)] px-1 text-[11px] text-[var(--muted)]">{navCopy("archived")}</span>}
        <span className="shrink-0 text-xs text-[var(--muted)]">{thread.updated_at && formatDate(new Date(thread.updated_at), { dateStyle: "medium" })}</span>
      </span>
      <span className="line-clamp-2 w-full break-words text-xs text-[var(--muted)]">
        {match.before}
        <mark className="rounded-sm bg-[var(--accent)]/25 text-[var(--fg)]">{match.match}</mark>
        {match.after}
      </span>
    </button>
  );
}

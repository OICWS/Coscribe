import { formatDate } from "../../lib/i18n";
import { copy } from "./copy";
import { useSentText } from "../../lib/useSentText";
import { useCallback, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { getDocComments, type DocComment } from "../../lib/docComments";
import { authorName, isAnswered } from "../../lib/slideComments";
import { CloseIcon, FilterIcon, MoreIcon } from "../icons";
import { PanelCommentButton } from "../artifacts";
import { SlideMenu, type MenuEntry } from "../slides";

/** While a sent comment waits for coscribe's answer, the panel looks for it this often. */
const ANSWER_POLL_MS = 5000;

/** The Doc's comments, kept fresh while an answer from coscribe is on its way. */
export function useDocComments(threadId: string, path: string, refreshKey: string) {
  const [comments, setComments] = useState<DocComment[]>([]);
  const [failed, setFailed] = useState<string | null>(null);
  const refresh = useCallback(
    () =>
      getDocComments(threadId, path).then(
        (loaded) => {
          setComments(loaded);
          setFailed(null);
        },
        (e: unknown) => setFailed(copy("readFailed", { reason: e instanceof Error ? e.message : String(e) })),
      ),
    [threadId, path],
  );
  useEffect(() => {
    void refresh();
  }, [refresh, refreshKey]);
  const waiting = comments.some((c) => c.sent && !c.resolved && !isAnswered(c));
  useEffect(() => {
    if (!waiting) return;
    const timer = setInterval(() => void refresh(), ANSWER_POLL_MS);
    return () => clearInterval(timer);
  }, [waiting, refresh]);
  // Whether it was stored: what was typed for it stays in its box when it was not.
  const act = useCallback(
    (job: Promise<unknown>): Promise<boolean> =>
      job.then(
        () => refresh().then(() => true),
        (e: unknown) => {
          setFailed(copy("writeFailed", { reason: e instanceof Error ? e.message : String(e) }));
          return false;
        },
      ),
    [refresh],
  );
  return { comments, failed, refresh, act };
}

type Filter = "open" | "resolved" | "all";
const filters = (): { value: Filter; label: string }[] => [
  { value: "open", label: copy("open") },
  { value: "resolved", label: copy("resolved") },
  { value: "all", label: copy("all") },
];

const time = (iso: string) => {
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? "" : formatDate(date, { hour: "2-digit", minute: "2-digit" });
};

function Avatar({ name }: { name: string }) {
  return (
    <span aria-hidden className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-[var(--accent)] text-[11px] font-medium text-white">
      {(name[0] ?? "?").toUpperCase()}
    </span>
  );
}

const ghost = "rounded-md px-2 py-1 text-xs text-[var(--muted)] hover:bg-[var(--card-bg)] hover:text-[var(--fg)]";

function EditForm({ text, onChange, onCancel, onSave }: { text: string; onChange: (text: string) => void; onCancel: () => void; onSave: () => void }) {
  return (
    <form
      className="mt-1.5"
      onSubmit={(e) => {
        e.preventDefault();
        onSave();
      }}
    >
      <textarea
        autoFocus
        aria-label={copy("editComment")}
        value={text}
        rows={3}
        className="w-full resize-none rounded-lg border border-[var(--border)] bg-[var(--field-bg)] p-2 text-sm outline-none focus:border-[var(--focus)]"
        onChange={(e) => onChange(e.target.value)}
      />
      <div className="mt-1 flex justify-end gap-1">
        <button type="button" className={ghost} onClick={onCancel}>
          {copy("cancel")}
        </button>
        <button type="submit" className="rounded-md bg-[var(--primary)] px-2.5 py-1 text-xs text-[var(--primary-fg)] hover:bg-[var(--primary-hover)]">
          {copy("save")}
        </button>
      </div>
    </form>
  );
}

function Card({
  comment,
  focused,
  hint,
  onResolve,
  onReply,
  onEdit,
  onDelete,
}: {
  comment: DocComment;
  focused: boolean;
  hint: string;
  onResolve: (resolved: boolean) => void;
  onReply: (text: string) => Promise<boolean>;
  onEdit: (text: string) => Promise<boolean>;
  onDelete: () => void;
}) {
  const [menu, setMenu] = useState<DOMRect | null>(null);
  const [editing, setEditing] = useState<string | null>(null);
  const reply = useSentText();
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (focused) ref.current?.scrollIntoView({ block: "nearest" });
  }, [focused]);
  const entries: MenuEntry[] = [
    { label: copy("edit"), onSelect: () => setEditing(comment.text) },
    { label: copy("delete"), danger: true, onSelect: onDelete },
  ];
  const answered = isAnswered(comment);
  return (
    <div ref={ref} className={`border-b border-[var(--border)] px-4 py-3 last:border-b-0 ${focused ? "bg-[var(--accent-soft)]" : ""}`} data-comment={comment.id}>
      <div className="mb-2 truncate border-l-2 border-[var(--border-hover)] pl-2 text-xs text-[var(--muted)]">{comment.detached ? copy("theTextThisWasOnIsGone") : hint}</div>
      <div className="flex items-center gap-2">
        <Avatar name={authorName(comment)} />
        <span className="text-sm font-medium">{authorName(comment)}</span>
        <span className="text-xs text-[var(--muted)]">{time(comment.created)}</span>
        <div className="flex-1" />
        <button
          type="button"
          aria-label={copy("commentOptions")}
          aria-haspopup="menu"
          className="flex h-6 w-6 items-center justify-center rounded-md text-[var(--muted)] hover:bg-[var(--card-bg)]"
          onClick={(e) => setMenu(e.currentTarget.getBoundingClientRect())}
        >
          <MoreIcon className="h-4 w-4" />
        </button>
      </div>
      {editing === null ? (
        <p className="mt-1.5 whitespace-pre-wrap text-sm">{comment.text}</p>
      ) : (
        <EditForm
          text={editing}
          onChange={setEditing}
          onCancel={() => setEditing(null)}
          onSave={() => {
            const sent = editing;
            if (!sent.trim()) return setEditing(null);
            void onEdit(sent.trim()).then((stored) => stored && setEditing((now) => (now === sent ? null : now)));
          }}
        />
      )}
      {comment.replies.map((r, i) => (
        <div key={i} className="mt-2 flex gap-2">
          <Avatar name={authorName(r)} />
          <div className="min-w-0 flex-1">
            <div className="text-xs">
              <span className="font-medium">{authorName(r)}</span> <span className="text-[var(--muted)]">{time(r.created)}</span>
            </div>
            <p className="whitespace-pre-wrap text-sm">{r.text}</p>
          </div>
        </div>
      ))}
      {comment.sent && !comment.resolved && !answered && <div className="mt-2 text-xs text-[var(--muted)]">{copy("waitingForCoscribe")}</div>}
      {!comment.sent && !comment.resolved && <div className="mt-2 text-xs text-[var(--muted)]">{copy("notSentToCoscribeYet")}</div>}
      <form
        className="mt-2 flex items-center gap-1"
        onSubmit={(e) => {
          e.preventDefault();
          void reply.send(onReply);
        }}
      >
        <input
          aria-label={copy("reply")}
          placeholder={copy("reply")}
          value={reply.text}
          className="h-7 min-w-0 flex-1 rounded-md border border-[var(--border)] bg-[var(--field-bg)] px-2 text-xs outline-none focus:border-[var(--focus)]"
          onChange={(e) => reply.setText(e.target.value)}
        />
        <button type="button" className={ghost} onClick={() => onResolve(!comment.resolved)}>
          {comment.resolved ? copy("reopen") : copy("resolve")}
        </button>
      </form>
      {menu && <SlideMenu anchor={menu} label={copy("comment")} width={150} entries={entries} onClose={() => setMenu(null)} />}
    </div>
  );
}

/** The comments of the Doc beside the page: filtered, each answerable, resolvable, editable and deletable;
 * the comments not yet sent to coscribe can go in one message. */
export function CommentsPopover({
  comments,
  focus,
  hintFor,
  onSendUnsent,
  onResolve,
  onReply,
  onEdit,
  onDelete,
  onClose,
}: {
  comments: DocComment[];
  focus: string | null;
  /** The words a comment is on, or the start of its block. */
  hintFor: (comment: DocComment) => string;
  /** Absent where there is no conversation to send to. */
  onSendUnsent?: (unsent: DocComment[]) => void;
  onResolve: (id: string, resolved: boolean) => void;
  onReply: (id: string, text: string) => Promise<boolean>;
  onEdit: (id: string, text: string) => Promise<boolean>;
  onDelete: (id: string) => void;
  onClose: () => void;
}) {
  const [filter, setFilter] = useState<Filter>("open");
  const [menu, setMenu] = useState<DOMRect | null>(null);
  const shown = comments.filter((c) => filter === "all" || (filter === "open" ? !c.resolved : c.resolved));
  const unsent = comments.filter((c) => !c.sent && !c.resolved);
  return (
    <div
      role="dialog"
      aria-label={copy("comments")}
      className="absolute right-3 top-3 z-20 flex max-h-[min(70vh,560px)] w-[360px] max-w-[calc(100%-1.5rem)] flex-col rounded-xl border border-[var(--border)] bg-[var(--bg)] shadow-[0_8px_28px_rgba(0,0,0,0.12)]"
    >
      <div className="flex items-center gap-2 border-b border-[var(--border)] px-4 py-3">
        <span className="text-sm font-medium">{copy("comments")}</span>
        <span className="text-sm text-[var(--muted)]">{comments.filter((c) => !c.resolved).length}</span>
        <div className="flex-1" />
        <button
          type="button"
          aria-label={copy("filterComments")}
          aria-haspopup="menu"
          title={filters().find((f) => f.value === filter)?.label}
          className="flex h-7 w-7 items-center justify-center rounded-md hover:bg-[var(--card-bg)]"
          onClick={(e) => setMenu(e.currentTarget.getBoundingClientRect())}
        >
          <FilterIcon className="h-4 w-4" />
        </button>
        <button type="button" aria-label={copy("closeComments")} className="flex h-7 w-7 items-center justify-center rounded-md hover:bg-[var(--card-bg)]" onClick={onClose}>
          <CloseIcon className="h-4 w-4" />
        </button>
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto">
        {shown.length === 0 && (
          <div className="px-4 py-6 text-center text-sm text-[var(--muted)]">{filter === "resolved" ? copy("noResolvedComments") : copy("noCommentsYetSelectSomeWordsTo")}</div>
        )}
        {shown.map((comment) => (
          <Card
            key={comment.id}
            comment={comment}
            focused={comment.id === focus}
            hint={hintFor(comment)}
            onResolve={(resolved) => onResolve(comment.id, resolved)}
            onReply={(text) => onReply(comment.id, text)}
            onEdit={(text) => onEdit(comment.id, text)}
            onDelete={() => onDelete(comment.id)}
          />
        ))}
      </div>
      {onSendUnsent && unsent.length > 0 && (
        <div className="border-t border-[var(--border)] p-3">
          <button type="button" className="h-8 w-full rounded-lg bg-[var(--primary)] text-sm text-[var(--primary-fg)] hover:bg-[var(--primary-hover)]" onClick={() => onSendUnsent(unsent)}>
            {copy("sendCount", { count: unsent.length })}
          </button>
        </div>
      )}
      {menu && (
        <SlideMenu
          anchor={menu}
          label={copy("showComments")}
          width={150}
          entries={filters().map((f) => ({ label: f.label, checked: filter === f.value, onSelect: () => setFilter(f.value) }))}
          onClose={() => setMenu(null)}
        />
      )}
    </div>
  );
}

/** The toggle in the panel's header: all the Doc's comments, with a dot while some are open. */
export function CommentsToggle({ shown, dot, onToggle }: { shown: boolean; dot: boolean; onToggle: () => void }) {
  const [slot, setSlot] = useState<HTMLElement | null>(null);
  const [menu, setMenu] = useState<DOMRect | null>(null);
  useEffect(() => setSlot(document.getElementById("doc-comments-toggle")), []);
  return slot
    ? createPortal(
        <>
          <PanelCommentButton pressed={shown} dot={dot} title={copy("showAllComments")} onToggle={onToggle} onMenu={setMenu} />
          {menu && (
            <SlideMenu
              anchor={menu}
              label={copy("comments")}
              width={220}
              entries={[{ label: copy("showAllComments"), checked: shown, onSelect: onToggle }, { note: copy("toCommentSelectSomeWords") }]}
              onClose={() => setMenu(null)}
            />
          )}
        </>,
        slot,
      )
    : null;
}

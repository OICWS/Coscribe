import { memo, useId } from "react";
import ReactMarkdown from "react-markdown";
import { inputClass, primaryButton, secondaryButton } from "../../lib/formStyles";
import { formatDate, formatNumber } from "../../lib/i18n";
import { byteSize, INDEX_LIMIT, nearLimit, noteName, notes, type MemoryView, type NoteFile } from "./workspaceNotes";
import { PlusIcon } from "../icons";
import { ToggleRow } from "../ToggleSwitch";

const muted = "text-[var(--muted)]";
const tag = "w-fit rounded-full bg-amber-500/10 px-2 py-0.5 text-xs text-amber-800 dark:text-amber-300";

function updated(iso: string) {
  return notes("updated", { date: formatDate(new Date(iso), { month: "short", day: "numeric" }) });
}

function NoteRow({ entry, onClick }: { entry: MemoryView["files"][number]; onClick: () => void }) {
  const index = entry.file === "MEMORY.md";
  return (
    <button type="button" onClick={onClick}
      className="grid min-h-11 w-full grid-cols-[minmax(0,1fr)_auto] items-center gap-x-3 gap-y-1 border-b border-[var(--border)] px-2 py-2 text-left hover:bg-[var(--card-bg)] @lg:grid-cols-[39%_minmax(0,1fr)_8.25rem]">
      <span className="truncate underline underline-offset-3" title={entry.file}>{entry.file}</span>
      <span className={`col-span-2 row-start-2 truncate empty:hidden @lg:col-span-1 @lg:col-start-2 @lg:row-start-1 @lg:empty:block ${muted}`}>
        {!entry.trusted ? <span className={tag}>{notes("review")}</span> :
          index && nearLimit(entry.bytes) ? <span className={tag}>{notes("almostFull")}</span> : entry.description}
      </span>
      <span className={`text-[13px] @lg:text-sm @lg:text-right ${muted}`}>{updated(entry.modified)}</span>
    </button>
  );
}

/** The goal was changed elsewhere while this one was being written: both texts, and a choice. */
function GoalConflict({ saved, onKeep, onDrop }: { saved: string; onKeep: () => void; onDrop: () => void }) {
  return (
    <div role="group" aria-label={notes("goalChanged")} className="mt-3 mb-6 rounded-xl border border-[var(--border)] p-3">
      <p className="font-medium">{notes("goalChanged")}</p>
      <p className={`mt-1 ${muted}`}>{notes("goalChangedHint")}</p>
      <p className="mt-2 max-h-40 overflow-y-auto rounded-lg bg-[var(--card-bg)] px-3 py-2 whitespace-pre-wrap">{saved || notes("noGoal")}</p>
      <div className="mt-3 flex flex-wrap justify-end gap-2">
        <button type="button" className={secondaryButton} onClick={onDrop}>{notes("useSavedGoal")}</button>
        <button type="button" className={secondaryButton} onClick={onKeep}>{notes("keepMyGoal")}</button>
      </div>
    </div>
  );
}

export function MemoryIndex({ view, goal, conflict, onGoal, onSave, onOpen, onNew }: {
  view: MemoryView;
  /** Set while the stored goal changed under an unsaved one. */
  conflict?: { onKeep: () => void; onDrop: () => void };
  goal: string;
  onGoal: (value: string) => void;
  onSave: (auto: boolean) => void;
  onOpen: (name: string) => void;
  onNew: (name: string) => void;
}) {
  const id = useId();
  const index = view.files.find(f => f.file === "MEMORY.md");
  const files = view.files.filter(f => f !== index);
  const changed = view.goal !== goal;
  const row = (entry: MemoryView["files"][number]) => <NoteRow key={entry.file} entry={entry} onClick={() => onOpen(entry.file)} />;
  return (
    <>
      <label htmlFor={id} className="font-medium">{notes("goal")}</label>
      <p className={muted}>{notes("goalHint")}</p>
      <textarea id={id} maxLength={8000} readOnly={!view.writable} value={goal} onChange={e => onGoal(e.target.value)}
        className={`${inputClass} mt-3 block h-20 resize-y border-transparent! bg-[var(--card-bg)]!`} />
      <div className="mt-2 mb-6 flex min-h-8 flex-wrap items-center justify-end gap-2">
        <span className={`text-[13px] tabular-nums ${muted}`}>{formatNumber(goal.length)} / {formatNumber(8000)}</span>
        {changed && !conflict && <>
          <button type="button" className={secondaryButton} onClick={() => onGoal(view.goal)}>{notes("cancel")}</button>
          <button type="button" className={primaryButton} disabled={!view.writable} onClick={() => onSave(view.auto)}>{notes("save")}</button>
        </>}
      </div>
      {conflict && <GoalConflict saved={view.goal} {...conflict} />}
      <ToggleRow className="items-start [&>span>span:first-child]:font-medium [&_.text-xs]:text-sm" label={notes("auto")} hint={notes("autoHint")} on={view.auto} onChange={onSave} disabled={!view.writable || changed} />
      <h3 className="mt-5 mb-3 font-medium">{notes("index")}</h3>
      <div className="-mx-2 border-t border-[var(--border)]">
        {index ? row(index) : view.writable && <button type="button" className="flex items-center gap-2 p-2" onClick={() => onNew("MEMORY.md")}>
          <PlusIcon className="size-4" />{notes("createIndex")}
        </button>}
      </div>
      <div className="mt-7 mb-2 flex min-h-8 items-center justify-between">
        <h3 className="font-medium">{notes("files")}</h3>
        {view.writable && <button type="button" className={secondaryButton} onClick={() => onNew("")}>{notes("add")}</button>}
      </div>
      <div className="-mx-2 border-t border-[var(--border)]">
        {files.map(row)}
        {!files.length && <p className={`p-2 ${muted}`}>{notes("empty")}</p>}
      </div>
    </>
  );
}

// Viewing an untrusted file must never load a remote image or follow a link.
const NoteBody = memo(function NoteBody({ text }: { text: string }) {
  return (
    <article className="prose prose-sm md-prose max-w-none">
      <ReactMarkdown skipHtml disallowedElements={["img", "a"]} unwrapDisallowed>{text}</ReactMarkdown>
    </article>
  );
});

export function NotePreview({ file, entry, stale, onTrust }: {
  file: NoteFile;
  entry?: MemoryView["files"][number];
  stale: boolean;
  onTrust?: () => void;
}) {
  const size = byteSize(file.text);
  const index = file.file === "MEMORY.md";
  return (
    <>
      <div className="my-3 flex flex-wrap items-center gap-x-3 gap-y-1">
        <span>{file.file}</span>
        {entry?.revision === file.revision && <span className={`text-xs ${muted}`}>{updated(entry.modified)}</span>}
        {index && <>
          <span className="h-1 w-14 overflow-hidden rounded-full bg-[var(--border)]">
            <span className="block h-full bg-amber-500" style={{ width: Math.min(100, size * 100 / INDEX_LIMIT) + "%" }} />
          </span>
          <span className={`text-xs ${muted}`}>{notes("capacity", { amount: formatNumber(size / 1024, { maximumFractionDigits: 1 }) })}</span>
        </>}
      </div>
      {stale && <p role="status" className="mb-3 text-[var(--muted)]">{notes("stale")}</p>}
      {!file.trusted && <div className="mb-3 flex flex-wrap items-center gap-2 rounded-lg bg-[var(--card-bg)] p-3">
        <p className="min-w-44 flex-1">{notes(onTrust ? "reviewHint" : "review")}</p>
        {onTrust && <button type="button" onClick={onTrust} className={secondaryButton}>{notes("trust")}</button>}
      </div>}
      {file.trusted ? <NoteBody text={file.text} /> : (
        // Show the exact text being approved, including comments or other hidden Markdown.
        <pre className="whitespace-pre-wrap">{file.text}</pre>
      )}
    </>
  );
}

export type NoteDraft = { file: string; text: string; revision: string | null };

export function NoteEditor({ draft, onChange, onCancel, onSave }: {
  draft: NoteDraft;
  onChange: (next: NoteDraft) => void;
  onCancel: () => void;
  onSave?: () => void;
}) {
  const name = draft.file.trim();
  const file = noteName(name);
  const size = byteSize(draft.text);
  const limit = file === "MEMORY.md" ? INDEX_LIMIT : 128 * 1024;
  const invalidName = !/^[\p{L}\p{N}_][\p{L}\p{N}_ .-]{0,99}\.md$/u.test(file)
    || /[. ]\.md$/.test(file) || (file.toLowerCase() === "memory.md" && file !== "MEMORY.md");
  // The index can't be deleted, so users must be able to clear its last note.
  const invalid = invalidName || (!draft.revision && !draft.text.trim()) || size > limit;
  return (
    <>
      {draft.revision == null ?
        <label className="block">{notes("name")}
          <input className={`${inputClass} mt-1`} value={draft.file} readOnly={!onSave} maxLength={103} aria-invalid={!!name && invalidName}
            onChange={e => onChange({ ...draft, file: e.target.value })} />
          {name && invalidName && <span className="text-xs text-[var(--danger)]">{notes("invalidName")}</span>}
        </label> : <p>{name}</p>}
      <textarea aria-label={notes("content")} className={`${inputClass} my-3 block h-80 resize-y font-mono`} value={draft.text} readOnly={!onSave}
        onChange={e => onChange({ ...draft, text: e.target.value })} />
      <div className="flex flex-wrap items-center justify-end gap-2">
        <span className={`mr-auto text-xs ${size > limit ? "text-[var(--danger)]" : muted}`}>
          {notes("size", { bytes: formatNumber(size), limit: formatNumber(limit) })}
        </span>
        <button type="button" className={secondaryButton} onClick={onCancel}>{notes("cancel")}</button>
        <button type="button" className={primaryButton} disabled={invalid || !onSave} onClick={onSave}>{notes("save")}</button>
      </div>
    </>
  );
}

import { useEffect, useLayoutEffect, useRef, useState, type RefObject } from "react";
import { secondaryButton } from "../../lib/formStyles";
import { formatNumber } from "../../lib/i18n";
import { byteSize, nearLimit, notes } from "./workspaceNotes";
import { ConfirmDialog } from "../ConfirmDialog";
import { useDockPanel } from "../dock";
import { AlertCircleIcon, ArrowLeftIcon, ArrowUpIcon, FolderIcon } from "../icons";
import { ListSkeleton } from "../Skeleton";
import { MemoryIndex, NoteEditor, NotePreview } from "./MemoryPages";
import { useWorkspaceMemory } from "./useWorkspaceMemory";

type Confirm = "delete" | "back" | "close" | "archive" | "reference";
type Memory = ReturnType<typeof useWorkspaceMemory>;

interface Props {
  threadId: string;
  workspaceName: string;
  folder: string;
  scope: string;
  closeRef: RefObject<(() => void) | null>;
  onClose: () => void;
  onDraft: (text: string) => void;
  canDraft?: boolean;
  initialFile?: string;
  initialRevision?: string;
  referenceKey?: number;
  onReferenceHandled?: (key: number) => void;
}

function MemoryContent({ m, stale, onBack, onRemove }: {
  m: Memory;
  stale: boolean;
  onBack: () => void;
  onRemove: () => void;
}) {
  const { view, file, draft, error } = m;
  const page = useRef<HTMLDivElement>(null);
  const mode = draft ? "edit" : file ? "view" : "list";
  useLayoutEffect(() => {
    // The activated button usually leaves the DOM on navigation. Keep Escape
    // and Tab working in the panel instead of returning focus to the page.
    if (m.busy || !page.current || document.activeElement !== document.body) return;
    const target = mode === "edit" ? page.current.querySelector<HTMLElement>("input, textarea") : page.current;
    target?.focus({ preventScroll: true });
  }, [mode, m.busy]);
  if (!view) return error ? (
    <div role="alert" className="space-y-3 p-4">
      <p>{notes(error)}</p>
      <button type="button" onClick={m.retry} className={secondaryButton}>{notes("retry")}</button>
    </div>
  ) : <ListSkeleton label={notes("loading")} className="p-4" />;
  return (
    <>
      {error && <div role="alert" className="mx-3 mt-3 flex flex-wrap items-center gap-2">
        <span className="text-[var(--danger)]">{notes(error)}</span>
        {error === "changed" && draft?.revision && (
          <button type="button" className={secondaryButton} onClick={() => m.edit({ ...draft, file: "", revision: null })}>
            {notes("keepDraft")}
          </button>
        )}
      </div>}
      <div ref={page} tabIndex={-1} className="@container min-h-0 flex-1 overflow-y-auto wrap-anywhere outline-none" key={mode}>
        <fieldset disabled={m.busy} aria-busy={m.busy} className="min-w-0 px-3.5 py-4 @2xl:pr-6">
          {!view.writable && <p className="mb-4 text-[var(--muted)]">{notes("readOnly")}</p>}
          {draft ? (
            <NoteEditor draft={draft} onChange={m.edit} onCancel={onBack}
              onSave={view.writable ? () => m.write(draft) : undefined} />
          ) : file ? (
            <>
              <div className="flex flex-wrap items-center gap-2">
                <button type="button" onClick={onBack} className="mr-auto flex items-center gap-1 rounded-md py-1 text-[var(--muted)] hover:text-[var(--fg)]">
                  <ArrowLeftIcon className="size-4" />{notes("memory")}
                </button>
                {view.writable && <>
                  {file.file !== "MEMORY.md" && <button type="button" className={secondaryButton} onClick={onRemove}>{notes("delete")}</button>}
                  <button type="button" className={secondaryButton} onClick={() => m.edit(file)}>{notes("edit")}</button>
                </>}
              </div>
              <NotePreview file={file} entry={view.files.find(row => row.file === file.file)} stale={stale}
                onTrust={view.writable ? () => m.write(file) : undefined} />
            </>
          ) : (
            <MemoryIndex view={view} goal={m.goal}
              conflict={m.goalConflict && view.writable ? { onKeep: m.keepGoal, onDrop: m.dropGoal } : undefined}
              onGoal={m.setGoal} onSave={m.save} onOpen={m.open}
              onNew={name => m.edit({ file: name, text: "", revision: null })} />
          )}
        </fieldset>
      </div>
    </>
  );
}

function MemoryRequest({ request, setRequest, onDraft, bytes, disabled, canDraft, onArchive }: {
  request: string;
  setRequest: (text: string) => void;
  onDraft: (text: string) => void;
  bytes: number;
  disabled: boolean;
  canDraft: boolean;
  onArchive?: () => void;
}) {
  const input = useRef<HTMLTextAreaElement>(null);
  function prepare() {
    setRequest(notes("archive", { bytes: formatNumber(bytes) }));
    input.current?.focus();
  }
  return (
    <div className="max-h-[45%] overflow-y-auto">
      {nearLimit(bytes) && (
        <div className="mx-3.5 my-3 flex items-start gap-2 rounded-xl border border-[var(--border)] p-4">
          <AlertCircleIcon className="mt-0.5 size-4 shrink-0 text-amber-600" />
          <div>
            <strong className="font-medium">{notes("warning")}</strong>
            <p className="mt-1 mb-2 text-[var(--muted)]">{notes("warningHint")}</p>
            <div className="flex flex-wrap gap-2">
              {onArchive && <button type="button" className={secondaryButton} onClick={onArchive} disabled={disabled}>{notes("organize")}</button>}
              <button type="button" className={secondaryButton} onClick={prepare}
                disabled={disabled || !canDraft || !!request}>{notes("prepare")}</button>
            </div>
          </div>
        </div>
      )}
      {!canDraft && <p className="mx-5 text-xs text-[var(--muted)]">{notes("finishDraft")}</p>}
      <div className="mx-3 mt-2 mb-2 flex items-end gap-2 rounded-3xl border border-[var(--border)] py-2 pr-2 pl-4 shadow-sm focus-within:border-[var(--border-hover)] sm:mx-5">
        <textarea ref={input} disabled={!canDraft} aria-label={notes("placeholder")} rows={1} maxLength={2000} value={request} placeholder={notes("placeholder")}
          onChange={e => setRequest(e.target.value)}
          className="field-sizing-content max-h-36 min-h-[30px] min-w-0 flex-1 resize-none bg-transparent py-1 outline-none" />
        <button type="button" disabled={disabled || !canDraft || !request.trim()} title={notes("draft")} aria-label={notes("draft")}
          className="flex size-[30px] shrink-0 items-center justify-center rounded-full bg-[var(--primary)] text-[var(--primary-fg)] disabled:bg-[var(--card-bg)] disabled:text-[var(--muted)]"
          onClick={() => onDraft(notes("request", { text: request.trim() }))}>
          <ArrowUpIcon className="size-4" />
        </button>
      </div>
    </div>
  );
}

// Open references only after the current workspace's drafts have recovered. A clicked
// reference stays visible until it is opened or explicitly cancelled, even after a failed save.
function useReferenceNavigation(m: Memory, file: string | undefined, revision: string | undefined, key: number, blocked: boolean, onHandled?: (key: number) => void) {
  const [handled, setHandled] = useState<string | null>(null);
  const mounted = useRef(false);
  useEffect(() => { mounted.current = true; return () => { mounted.current = false; }; }, []);
  const [opened, setOpened] = useState<{ file: string; revision?: string } | null>(null);
  const token = file ? JSON.stringify([key, file, revision]) : null;
  const pending = token !== handled ? file : undefined;
  useEffect(() => {
    if (!pending || !m.view || m.busy || blocked) return;
    setHandled(token);
    void m.open(pending).then(ok => {
      if (!mounted.current) return;
      if (ok) setOpened({ file: pending, revision });
      onHandled?.(key);
    });
  }, [pending, token, revision, m.view, m.busy, m.open, blocked, key, onHandled]);
  return {
    pending, cancel: () => { setHandled(token); onHandled?.(key); },
    stale: !!m.file && !!opened?.revision && opened.file === m.file.file && opened.revision !== m.file.revision,
  };
}

function PendingReference({ file, disabled, onCancel, onDiscard }: {
  file: string; disabled: boolean; onCancel: () => void; onDiscard: () => void;
}) {
  return <div className="mx-3.5 mt-2 rounded-lg border border-[var(--border)] bg-[var(--card-bg)] p-3">
    <p role="status" className="font-medium wrap-anywhere">{notes("referencePending", { file })}</p>
    <p className="mt-1 text-xs text-[var(--muted)]">{notes("referenceHint")}</p>
    <div className="mt-2 flex flex-wrap gap-2">
      <button type="button" className={secondaryButton} onClick={onCancel}>{notes("cancelReference")}</button>
      <button type="button" className={secondaryButton} disabled={disabled} onClick={onDiscard}>{notes("discardReference")}</button>
    </div>
  </div>;
}

// A pending request belongs to the conversation and workspace it was written in.
const requests = new Map<string, string>();

export function WorkspaceMemoryPanel({ threadId, workspaceName, folder, scope, closeRef, onClose, onDraft, initialFile, initialRevision, referenceKey = 0, onReferenceHandled, canDraft = true }: Props) {
  const dock = useDockPanel();
  const m = useWorkspaceMemory(threadId);
  const [confirm, setConfirm] = useState<Confirm | null>(null);
  const [request, setText] = useState(() => requests.get(scope) ?? "");
  function setRequest(value: string) {
    setText(value);
    if (value) requests.set(scope, value);
    else requests.delete(scope);
  }
  const changed = !!m.view && m.goal !== m.view.goal;
  const editing = changed || !!m.draft;
  const reference = useReferenceNavigation(m, initialFile, initialRevision, referenceKey, editing || !!confirm, onReferenceHandled);
  function close() {
    if (m.busy || confirm) return;
    if (changed || m.dirty || request.trim()) setConfirm("close");
    else onClose();
  }
  useLayoutEffect(() => {
    closeRef.current = close;
    return () => { closeRef.current = null; };
  });
  function back() {
    if (m.dirty) setConfirm("back");
    else m.back();
  }
  function accept() {
    setConfirm(null);
    if (confirm === "close") { m.discard(); setRequest(""); onClose(); }
    if (confirm === "back") m.back();
    if (confirm === "reference") m.discard();
    if (confirm === "delete" && m.file) void m.remove(m.file);
    if (confirm === "archive") void m.archive();
  }
  return (
    <section aria-label={dock.id === null ? notes("memory") : undefined} className="flex h-full min-h-0 flex-col text-sm leading-normal"
      onKeyDown={event => {
        if (event.key !== "Escape" || event.nativeEvent.isComposing || event.defaultPrevented || confirm) return;
        event.preventDefault();
        event.stopPropagation();
        if (!m.busy && (m.draft || m.file)) back();
        else close();
      }}>
      <div className="flex h-12 shrink-0 items-center gap-2 px-3" {...dock.headerProps}>
        <h2 className="min-w-0 flex-1 truncate px-1 text-[15px]">{notes("memory")}</h2>
        {dock.controls}
      </div>
      <div className="mx-3.5 mb-1 flex min-w-0 items-center gap-2 rounded-lg border border-[var(--border)] px-3 py-2">
        <FolderIcon className="size-4 shrink-0 text-[var(--muted)]" />
        <div className="min-w-0">
          <p className="truncate font-medium" title={workspaceName}>{workspaceName}</p>
          <p className="truncate text-xs text-[var(--muted)]" title={folder}>{folder}</p>
        </div>
      </div>
      {reference.pending && editing && <PendingReference file={reference.pending} disabled={m.busy}
        onCancel={reference.cancel} onDiscard={() => setConfirm("reference")} />}
      <MemoryContent m={m} stale={reference.stale} onBack={back} onRemove={() => setConfirm("delete")} />
      {m.view?.writable && !m.draft && <MemoryRequest request={request} setRequest={setRequest} canDraft={canDraft}
        bytes={m.file?.file === "MEMORY.md" ? byteSize(m.file.text) : 0} disabled={m.busy || changed}
        onArchive={m.file?.trusted ? () => setConfirm("archive") : undefined}
        onDraft={text => { onDraft(text); setRequest(""); onClose(); }} />}
      {confirm && <ConfirmDialog modal tone={confirm === "archive" ? "neutral" : "danger"}
        title={confirm === "archive" ? notes("confirmArchive") : confirm === "delete" ? notes("confirmDelete", { file: m.file!.file }) : notes("confirmDiscard")}
        description={notes(confirm === "archive" ? "archiveHint" : confirm === "delete" ? "deleteHint" : confirm === "reference" ? "discardReferenceHint" : "discardHint")}
        confirmLabel={notes(confirm === "archive" ? "organize" : confirm === "delete" ? "delete" : confirm === "reference" ? "discardAndOpen" : "discard")} cancelLabel={notes("cancel")}
        onCancel={() => setConfirm(null)} onConfirm={accept} />}
    </section>
  );
}

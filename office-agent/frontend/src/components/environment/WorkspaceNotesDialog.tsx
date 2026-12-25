import { useId, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { secondaryButton } from "../../lib/formStyles";
import { formatNumber } from "../../lib/i18n";
import { DIALOG_BACKDROP_CLASS } from "../../lib/titleBar";
import { byteSize, nearLimit, notes } from "./workspaceNotes";
import { ConfirmDialog } from "../ConfirmDialog";
import { AlertCircleIcon, ArrowLeftIcon, ArrowUpIcon, CloseIcon, FolderIcon } from "../icons";
import { ListSkeleton } from "../Skeleton";
import { MemoryIndex, NoteEditor, NotePreview } from "./MemoryPages";
import { useWorkspaceMemory } from "./useWorkspaceMemory";

type Tab = "memory" | "rules";
type Confirm = "delete" | "back" | "close" | "archive";
type Memory = ReturnType<typeof useWorkspaceMemory>;

interface Props {
  threadId: string;
  workspaceName: string;
  onClose: () => void;
  onDraft: (text: string) => void;
  canDraft?: boolean;
  initialFile?: string;
  initialRevision?: string;
  initialTab?: Tab;
  rules?: ReactNode;
  rulesCount?: number;
}

// Keep the underlying conversation (or memory panel, during confirmation)
// out of the tab order. Restore focus to the opener when the portal closes.
function useDialogFocus<T extends HTMLElement>(open: boolean) {
  const ref = useRef<T>(null);
  useLayoutEffect(() => {
    const dialog = ref.current?.closest<HTMLElement>('[role="dialog"]');
    if (!open || !dialog) return;
    const previous = document.activeElement;
    const background = Array.from(document.body.children).filter((node): node is HTMLElement =>
      node instanceof HTMLElement && !node.inert && !node.contains(dialog));
    (dialog.querySelector("button") ?? dialog).focus({ preventScroll: true });
    for (const node of background) node.inert = true;
    return () => {
      for (const node of background) node.inert = false;
      if (previous instanceof HTMLElement) previous.focus({ preventScroll: true });
    };
  }, [open]);
  return ref;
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
            <MemoryIndex view={view} goal={m.goal} onGoal={m.setGoal} onSave={m.save} onOpen={m.open}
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

const tabStyle = "flex h-[37px] items-center gap-1.5 border-b-2 border-transparent text-[var(--muted)] hover:text-[var(--fg)] aria-pressed:border-[var(--fg)] aria-pressed:font-semibold aria-pressed:text-[var(--fg)]";

export function WorkspaceNotesDialog({ threadId, workspaceName, onClose, onDraft, initialFile, initialRevision, initialTab, rules, rulesCount, canDraft = true }: Props) {
  const m = useWorkspaceMemory(threadId, initialFile);
  const [tab, setTab] = useState<Tab>(rules ? initialTab ?? "memory" : "memory");
  const [confirm, setConfirm] = useState<Confirm | null>(null);
  const [request, setRequest] = useState("");
  const titleId = useId();
  const dialog = useDialogFocus<HTMLDivElement>(true);
  const question = useDialogFocus<HTMLSpanElement>(!!confirm);
  const changed = !!m.view && m.goal !== m.view.goal;
  const stale = !!m.file && !!initialRevision && initialFile === m.file.file && initialRevision !== m.file.revision;
  function close() {
    if (m.busy) return;
    if (changed || m.dirty || request.trim()) setConfirm("close");
    else onClose();
  }
  function back() {
    if (m.dirty) setConfirm("back");
    else m.back();
  }
  function accept() {
    setConfirm(null);
    if (confirm === "close") { m.discard(); onClose(); }
    if (confirm === "back") m.back();
    if (confirm === "delete" && m.file) void m.remove(m.file);
    if (confirm === "archive") void m.archive();
  }
  return createPortal(
    <div className={DIALOG_BACKDROP_CLASS} onClick={event => { if (event.target === event.currentTarget) close(); }}
      onKeyDown={event => {
        if (event.key !== "Escape" || event.nativeEvent.isComposing || event.defaultPrevented) return;
        event.stopPropagation();
        if (confirm) setConfirm(null);
        else if (!m.busy && tab === "memory" && (m.draft || m.file)) back();
        else close();
      }}>
      <div ref={dialog} role="dialog" aria-modal="true" aria-labelledby={titleId} tabIndex={-1}
        className="flex h-[min(780px,100%)] w-full max-w-[768px] flex-col overflow-hidden rounded-[14px] border border-[var(--border)] bg-[var(--panel-bg)] text-[14.25px] leading-[21px] tracking-[0.01em] [--muted:#686665] dark:[--muted:#bfbdbc] shadow-[var(--shadow)]">
        <header className="flex min-h-[39px] shrink-0 items-center gap-2 pt-1.5 pr-2 pb-1 pl-3.5">
          <FolderIcon className="size-4 shrink-0" />
          <h2 className="mr-auto truncate font-medium" id={titleId}>{workspaceName}</h2>
          <button type="button" className="flex size-7 shrink-0 items-center justify-center rounded-md hover:bg-[var(--card-bg)]"
            onClick={close} aria-label={notes("close")} disabled={m.busy}><CloseIcon className="size-4" /></button>
        </header>
        <div className="flex shrink-0 items-center gap-5 border-b border-[var(--border)] px-3.5">
          <button type="button" className={tabStyle} aria-pressed={tab === "memory"} onClick={() => setTab("memory")}>{notes("memory")}</button>
          {rules && <button type="button" className={tabStyle} aria-pressed={tab === "rules"} onClick={() => setTab("rules")}>
            {notes("rules")}{rulesCount != null && <span className="text-xs font-normal text-[var(--muted)]">{formatNumber(rulesCount)}</span>}
          </button>}
        </div>
        <section className={tab === "memory" ? "flex min-h-0 flex-1 flex-col" : "hidden"} aria-label={notes("memory")}>
          <MemoryContent m={m} stale={stale} onBack={back} onRemove={() => setConfirm("delete")} />
          {m.view?.writable && !m.draft && <MemoryRequest request={request} setRequest={setRequest} canDraft={canDraft}
            bytes={m.file?.file === "MEMORY.md" ? byteSize(m.file.text) : 0} disabled={m.busy || changed}
            onArchive={m.file?.trusted ? () => setConfirm("archive") : undefined}
            onDraft={text => { onDraft(text); onClose(); }} />}
        </section>
        {rules && <section className={tab === "rules" ? "flex min-h-0 flex-1 flex-col" : "hidden"} aria-label={notes("rules")}>{rules}</section>}
      </div>
      {confirm && <ConfirmDialog tone={confirm === "archive" ? "neutral" : "danger"}
        title={confirm === "archive" ? notes("confirmArchive") : confirm === "delete" ? notes("confirmDelete", { file: m.file!.file }) : notes("confirmDiscard")}
        description={<span ref={question}>{notes(confirm === "archive" ? "archiveHint" : confirm === "delete" ? "deleteHint" : "discardHint")}</span>}
        confirmLabel={notes(confirm === "archive" ? "organize" : confirm === "delete" ? "delete" : "discard")} cancelLabel={notes("cancel")}
        onCancel={() => setConfirm(null)} onConfirm={accept} />}
    </div>,
    document.body,
  );
}

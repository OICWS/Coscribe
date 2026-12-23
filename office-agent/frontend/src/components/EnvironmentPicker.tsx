import { notes } from "../lib/workspaceNotes";
import { WorkspaceSettingsDialog } from "./environment";
import { msg } from "../lib/workspaceCopy";
import { useCallback, useEffect, useMemo, useRef, useState, type CSSProperties, type ReactElement, type RefObject } from "react";
import { createPortal } from "react-dom";
import { useComposerAction } from "../lib/menuCommands";
import { getEnvironments } from "../lib/rest";
import type { Environment } from "../types/settings";
import { DEFAULT_ENVIRONMENT, EnvironmentDialog } from "./EnvironmentDialog";
import { BookOpenIcon, CheckIcon, ListChecksIcon, PlusIcon, SearchIcon, SettingsIcon } from "./icons";

interface EnvironmentPickerProps {
  /** The id of the environment this conversation (or task) uses. */
  current: string;
  /** While a turn runs: the turn keeps the environment it started with. */
  disabled: boolean;
  onPick: (id: string, revision?: string) => void;
  update?: Record<string, string> | null;
  folder?: string;
  /** A scheduled task's form: its runs use the environment, and the menu's Choose Environment…
   * stays with the conversation. */
  forTask?: boolean;
  conversation?: { threadId: string; canDraft: boolean; onDraft: (text: string) => void };
}

/** The open picker: a search box, the environments with a gear each, and New environment (an
 * edit of null). */
function EnvironmentMenu({
  environments,
  current,
  query,
  onQuery,
  onPick,
  onEdit,
  onNotes,
  placement,
  menuRef,
}: {
  environments: Environment[];
  current: string;
  query: string;
  onQuery: (query: string) => void;
  onPick: (id: string) => void;
  onEdit: (id: string | null) => void;
  onNotes?: (tab: "memory" | "rules") => void;
  /** Set when the menu is portaled out of a clipping dialog: fixed, below the button. */
  placement?: CSSProperties;
  menuRef: RefObject<HTMLDivElement | null>;
}) {
  const shown = environments.filter((e) => e.name.toLowerCase().includes(query.trim().toLowerCase()));
  return (
    <div
      ref={menuRef}
      style={placement}
      className={`${placement ? "fixed z-[60]" : "absolute bottom-full left-0 z-20 mb-1"} w-72 rounded-[10px] border border-[var(--border)] bg-[var(--panel-bg)] p-1 shadow-[var(--shadow)]`}
    >
      <div className="flex items-center gap-2 px-2.5 py-1.5">
        <SearchIcon className="h-4 w-4 shrink-0 text-[var(--muted)]" />
        <input
          aria-label={msg("search")}
          autoFocus
          className="min-w-0 flex-1 bg-transparent text-sm outline-none placeholder:text-[var(--muted)]"
          placeholder={msg("search")}
          value={query}
          onChange={(e) => onQuery(e.target.value)}
        />
      </div>
      <div className="mx-1 my-1 border-t border-[var(--border)]" />
      <ul className="max-h-64 overflow-y-auto">
        {shown.map((environment) => (
          <li key={environment.id} className="flex items-center rounded-md hover:bg-[var(--card-bg)]">
            <button
              type="button"
              role="menuitemradio"
              aria-checked={environment.id === current}
              className="flex min-w-0 flex-1 items-center gap-2.5 px-2.5 py-2 text-left text-sm"
              onClick={() => onPick(environment.id)}
            >
              <span className="flex h-4 w-4 shrink-0 items-center justify-center">
                {environment.id === current && <CheckIcon className="h-4 w-4" />}
              </span>
              <span className="truncate">{environment.name}</span>
            </button>
            <button
              type="button"
              aria-label={msg("editName", { name: environment.name })}
              className="mr-1 flex h-7 w-7 shrink-0 items-center justify-center rounded-md text-[var(--muted)] hover:bg-[var(--bg)] hover:text-[var(--fg)]"
              onClick={() => onEdit(environment.id)}
            >
              <SettingsIcon className="h-4 w-4" />
            </button>
          </li>
        ))}
        {shown.length === 0 && <li className="px-2.5 py-2 text-sm text-[var(--muted)]">{msg("noMatches")}</li>}
      </ul>
      {onNotes && <>
        <div className="mx-1 my-1 border-t border-[var(--border)]" />
        {(["memory", "rules"] as const).map(tab => {
          const Icon = tab === "memory" ? BookOpenIcon : ListChecksIcon;
          return <button key={tab} type="button" onClick={() => onNotes(tab)}
            className="flex w-full items-center gap-2.5 rounded-md px-2.5 py-2 text-left text-sm hover:bg-[var(--card-bg)]">
            <Icon className="h-4 w-4 shrink-0 text-[var(--muted)]" />
            {notes(tab)}
          </button>;
        })}
      </>}
      <div className="mx-1 my-1 border-t border-[var(--border)]" />
      <button
        type="button"
        className="flex w-full items-center gap-2.5 rounded-md px-2.5 py-2 text-left text-sm hover:bg-[var(--card-bg)]"
        onClick={() => onEdit(null)}
      >
        <PlusIcon className="h-4 w-4 shrink-0 text-[var(--muted)]" />
        {msg("new")}
      </button>
    </div>
  );
}

/** Closes the open menu on a press outside the button's root and the (possibly portaled) menu. */
function useCloseOnOutsidePress(
  open: boolean,
  roots: RefObject<HTMLElement | null>[],
  close: () => void,
) {
  useEffect(() => {
    if (!open) return;
    const handler = (event: MouseEvent) => {
      if (!roots.some((root) => root.current?.contains(event.target as Node))) close();
    };
    document.addEventListener("mousedown", handler);
    return () => document.removeEventListener("mousedown", handler);
  }, [open, roots, close]);
}

function useEnvironments(current: string) {
  const [environments, setEnvironments] = useState<Environment[]>([]);
  const reload = useCallback(() => {
    getEnvironments()
      .then((result) => setEnvironments(result.environments))
      .catch(() => undefined);
  }, []);
  useEffect(reload, [reload, current]);
  const chosen = environments.find((e) => e.id === current);
  const label = chosen?.name ?? (current === DEFAULT_ENVIRONMENT ? msg("default") : msg("workspace"));
  return { environments, reload, label };
}

function useNotesLink(threadId?: string) {
  const [dialog, setDialog] = useState<{ tab?: "memory" | "rules"; file?: string; revision?: string } | null>(null);
  useEffect(() => {
    if (!threadId) return;
    const show = (event: Event) => {
      const { detail } = event as CustomEvent<{ threadId: string; file: string; revision?: string }>;
      if (detail?.threadId === threadId) {
        setDialog({ file: detail.file, revision: detail.revision });
      }
    };
    window.addEventListener("coscribe:memory", show);
    return () => window.removeEventListener("coscribe:memory", show);
  }, [threadId]);
  return { dialog, setDialog };
}

/** Which environment this conversation uses: search, pick, edit one with its gear, or make a new
 * one. Saved changes are offered to each chat. */
export function EnvironmentPicker({ current, disabled, onPick, update, folder, conversation, forTask = false }: EnvironmentPickerProps) {
  const [open, setOpen] = useState(false);
  const [preview, setPreview] = useState(false);
  useEffect(() => setPreview(false), [current, update?.saved]);
  const { dialog, setDialog } = useNotesLink(!forTask && folder ? conversation?.threadId : undefined);
  const [query, setQuery] = useState("");
  const [editing, setEditing] = useState<string | null | undefined>(undefined);
  const [placement, setPlacement] = useState<CSSProperties | undefined>(undefined);
  const rootRef = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const menuRef = useRef<HTMLDivElement>(null);
  const roots = useMemo(() => [rootRef, menuRef], []);
  useCloseOnOutsidePress(open, roots, useCallback(() => { setOpen(false); setPreview(false); }, []));

  const { environments, reload, label } = useEnvironments(current);
  useComposerAction("open-folder", () => {
    if (!disabled && !forTask) setOpen(true);
  });

  const pick = (id: string) => {
    setOpen(false);
    setQuery("");
    if (id !== current) onPick(id);
  };

  const wrapMenu = (menu: ReactElement) => (placement ? createPortal(menu, document.body) : menu);

  return (
    <div className="relative flex min-w-0 max-w-72" ref={rootRef}>
      <button
        type="button" ref={trigger}
        disabled={disabled}
        title={
          forTask
            ? msg("chooseTask")
            : disabled
              ? msg("busy")
              : msg("chooseChat")
        }
        aria-expanded={open}
        className="flex h-8 max-w-full items-center rounded-lg px-2 text-sm text-[var(--muted)] hover:bg-[var(--card-bg)] hover:text-[var(--fg)] disabled:opacity-50 disabled:hover:bg-transparent"
        onClick={() => {
          setPreview(false);
          if (!open) {
            reload();
            // The task form scrolls and clips, so its menu is portaled out and opens downward.
            const rect = rootRef.current?.getBoundingClientRect();
            setPlacement(forTask && rect ? { top: rect.bottom + 4, left: rect.left } : undefined);
          }
          setOpen((v) => !v);
        }}
      >
        <span className="truncate">{label}</span>
      </button>
      {update && <>
        <button type="button" aria-expanded={preview} onClick={() => { setOpen(false); setPreview(!preview); }}
          className="shrink-0 rounded-lg px-2 text-xs font-medium text-[var(--fg)] hover:bg-[var(--card-bg)]">
          {msg("available")}
        </button>
        {preview && <WorkspaceUpdate update={update} folder={folder} disabled={disabled} apply={() => onPick(current, update.saved)} />}
      </>}
      {open &&
        wrapMenu(
          <EnvironmentMenu
            placement={placement}
            menuRef={menuRef}
            environments={environments}
            current={current}
            query={query}
            onQuery={setQuery}
            onPick={pick}
            onNotes={!forTask && conversation && folder ? tab => { setOpen(false); setDialog({ tab }); } : undefined}
            onEdit={(id) => {
              setOpen(false);
              setEditing(id);
            }}
          />,
        )}
      {dialog && conversation && !forTask && folder && (
        <WorkspaceSettingsDialog {...conversation} workspaceName={label}
          initialTab={dialog.tab} initialFile={dialog.file} initialRevision={dialog.revision}
          onClose={() => { setDialog(null); queueMicrotask(() => trigger.current?.focus()); }} />
      )}
      {editing !== undefined && (
        <EnvironmentDialog
          environmentId={editing}
          returnFocus={trigger}
          onSaved={(environment) => {
            reload();
            // A new one is made to be used here.
            if (editing === null && !disabled) onPick(environment.id);
          }}
          onDeleted={reload}
          onClose={() => setEditing(undefined)}
        />
      )}
    </div>
  );
}


function WorkspaceUpdate({ update, folder, disabled, apply }: {
  update: Record<string, string>;
  folder?: string;
  disabled: boolean;
  apply: () => void;
}) {
  return (
    <div role="region" aria-label={msg("updateLabel")} className="absolute bottom-full left-0 z-20 mb-2 w-80 max-w-[85vw] rounded-xl border border-[var(--border)] bg-[var(--panel-bg)] p-4 text-sm text-[var(--fg)] shadow-[var(--shadow)]">
      <p className="font-medium">{msg("saved")}</p>
      <dl className="my-3 space-y-2 break-all text-xs">
        <div><dt className="text-[var(--muted)]">{msg("current")}</dt><dd>{folder}</dd></div>
        <div><dt className="text-[var(--muted)]">{msg("savedFolder")}</dt><dd>{update.folder}</dd></div>
        <div><dt className="text-[var(--muted)]">{msg("changes")}</dt><dd>{update.changes}</dd></div>
      </dl>
      <button type="button" disabled={disabled} onClick={() => apply()}
        className="w-full rounded-lg bg-[var(--fg)] p-2 text-sm text-[var(--bg)] disabled:opacity-50">
        {disabled ? msg("wait") : msg("apply")}
      </button>
    </div>
  );
}

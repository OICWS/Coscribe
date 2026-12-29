import { useCallback, useEffect, useRef, useState, type CSSProperties, type KeyboardEvent, type ReactElement, type RefObject } from "react";
import { createPortal } from "react-dom";
import { useComposerAction } from "../lib/menuCommands";
import { getEnvironments } from "../lib/rest";
import type { Environment } from "../types/settings";
import { DEFAULT_ENVIRONMENT, EnvironmentDialog } from "./EnvironmentDialog";
import { CheckIcon, FolderIcon, ReloadIcon, PlusIcon, SearchIcon, SettingsIcon } from "./icons";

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
  placement,
  menuRef,
}: {
  environments: Environment[];
  current: string;
  query: string;
  onQuery: (query: string) => void;
  onPick: (id: string) => void;
  onEdit: (id: string | null) => void;
  /** Set when the menu is portaled out of a clipping dialog: fixed, below the button. */
  placement?: CSSProperties;
  menuRef: RefObject<HTMLDivElement | null>;
}) {
  const shown = environments.filter((e) => e.name.toLowerCase().includes(query.trim().toLowerCase()));
  return (
    <div
      ref={menuRef}
      data-native-overlay=""
      style={placement}
      className={`${placement ? "fixed z-[60]" : "absolute bottom-full left-0 z-20 mb-1 max-w-full @[620px]:max-w-none"} w-72 rounded-[10px] border border-[var(--border)] bg-[var(--panel-bg)] p-1 shadow-[var(--shadow)]`}
    >
      <div className="flex items-center gap-2 px-2.5 py-1.5">
        <SearchIcon className="h-4 w-4 shrink-0 text-[var(--muted)]" />
        <input
          aria-label="Search workspaces"
          autoFocus
          className="min-w-0 flex-1 bg-transparent text-sm outline-none placeholder:text-[var(--muted)]"
          placeholder="Search workspaces"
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
              aria-label={`Edit ${environment.name}`}
              className="mr-1 flex h-7 w-7 shrink-0 items-center justify-center rounded-md text-[var(--muted)] hover:bg-[var(--bg)] hover:text-[var(--fg)]"
              onClick={() => onEdit(environment.id)}
            >
              <SettingsIcon className="h-4 w-4" />
            </button>
          </li>
        ))}
        {shown.length === 0 && <li className="px-2.5 py-2 text-sm text-[var(--muted)]">No workspace matches.</li>}
      </ul>
      <div className="mx-1 my-1 border-t border-[var(--border)]" />
      <button
        type="button"
        className="flex w-full items-center gap-2.5 rounded-md px-2.5 py-2 text-left text-sm hover:bg-[var(--card-bg)]"
        onClick={() => onEdit(null)}
      >
        <PlusIcon className="h-4 w-4 shrink-0 text-[var(--muted)]" />
        New workspace
      </button>
    </div>
  );
}

/** A task's menu can be portaled out of the dialog, so either root counts as inside. */
function useWorkspaceMenu(saved: string | undefined, current: string) {
  const [open, setOpen] = useState(false);
  const [preview, setPreview] = useState(false);
  const rootRef = useRef<HTMLDivElement>(null);
  const menuRef = useRef<HTMLDivElement>(null);
  useEffect(() => setPreview(false), [current, saved]);
  const close = () => {
    setOpen(false);
    setPreview(false);
  };
  useEffect(() => {
    if (!open && !preview) return;
    const handler = (event: MouseEvent) => {
      const target = event.target as Node;
      if (!rootRef.current?.contains(target) && !menuRef.current?.contains(target)) close();
    };
    document.addEventListener("mousedown", handler);
    return () => document.removeEventListener("mousedown", handler);
  }, [open, preview]);
  const onKeyDown = (event: KeyboardEvent) => {
    if (event.key !== "Escape" || (!open && !preview)) return;
    event.stopPropagation();
    close();
    rootRef.current?.querySelector("button")?.focus();
  };
  return { open, setOpen, preview, setPreview, rootRef, menuRef, onKeyDown };
}

/** Which environment this conversation uses: search, pick, edit one with its gear, or make a new
 * one. Saved changes are offered to each chat. */
export function EnvironmentPicker({ current, disabled, onPick, update, folder, forTask = false }: EnvironmentPickerProps) {
  const { open, setOpen, preview, setPreview, rootRef, menuRef, onKeyDown } = useWorkspaceMenu(update?.saved, current);
  const [query, setQuery] = useState("");
  const [environments, setEnvironments] = useState<Environment[]>([]);
  const [editing, setEditing] = useState<string | null | undefined>(undefined);
  const [placement, setPlacement] = useState<CSSProperties | undefined>(undefined);

  const reload = useCallback(() => {
    getEnvironments()
      .then((result) => setEnvironments(result.environments))
      .catch(() => undefined);
  }, []);
  useEffect(reload, [reload, current]);
  useComposerAction("open-folder", () => {
    if (!disabled && !forTask) setOpen(true);
  });

  const chosen = environments.find((e) => e.id === current);
  const label = chosen?.name ?? (current === DEFAULT_ENVIRONMENT ? "Default" : "Workspace");
  const pick = (id: string) => {
    setOpen(false);
    setQuery("");
    if (id !== current) onPick(id);
  };

  const wrapMenu = (menu: ReactElement) => (placement ? createPortal(menu, document.body) : menu);

  return (
    <div className={`flex min-w-0 max-w-72 ${forTask ? "relative" : "@[620px]:relative"}`} ref={rootRef} onKeyDown={onKeyDown}>
      <button
        type="button"
        disabled={disabled}
        title={
          forTask
            ? "Choose the workspace this task's runs use"
            : disabled
              ? "The workspace can't change while a reply is running"
              : "Choose this conversation's workspace"
        }
        aria-expanded={open}
        className="flex h-8 min-w-8 max-w-full items-center gap-1.5 rounded-lg px-2 text-sm text-[var(--muted)] hover:bg-[var(--card-bg)] hover:text-[var(--fg)] disabled:opacity-50 disabled:hover:bg-transparent"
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
        {!forTask && <span title={label} aria-hidden="true" className="shrink-0"><FolderIcon className="size-4" strokeWidth={1.8} /></span>}
        <span className={forTask ? "truncate" : "truncate @max-[490px]:sr-only"}>{label}</span>
      </button>
      {update && <>
        <button type="button" aria-expanded={preview} onClick={() => { setOpen(false); setPreview(!preview); }}
          title="Update available" className="flex h-8 shrink-0 items-center rounded-lg px-2 text-xs font-medium text-[var(--accent-ink)] hover:bg-[var(--card-bg)]">
          <ReloadIcon aria-hidden="true" className="size-4 @[720px]:hidden" />
          <span className="@max-[720px]:sr-only">Update available</span>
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
            onEdit={(id) => {
              setOpen(false);
              setEditing(id);
            }}
          />,
        )}
      {editing !== undefined && (
        <EnvironmentDialog
          environmentId={editing}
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
    <div role="region" data-native-overlay="" aria-label="Workspace update" className="absolute bottom-full left-0 z-20 mb-2 w-80 max-w-[85vw] @max-[620px]:max-w-full whitespace-normal rounded-xl border border-[var(--border)] bg-[var(--panel-bg)] p-4 text-sm text-[var(--fg)] shadow-[var(--shadow)]">
      <p className="font-medium">Saved, not applied to this chat</p>
      <dl className="my-3 space-y-2 break-all text-xs">
        <div><dt className="text-[var(--muted)]">Current folder</dt><dd>{folder}</dd></div>
        <div><dt className="text-[var(--muted)]">Saved folder</dt><dd>{update.folder}</dd></div>
        <div><dt className="text-[var(--muted)]">Changes</dt><dd>{update.changes}</dd></div>
      </dl>
      <button type="button" disabled={disabled} onClick={() => apply()}
        className="w-full rounded-lg bg-[var(--fg)] p-2 text-sm text-[var(--bg)] disabled:opacity-50">
        {disabled ? "Wait for the reply to finish" : "Apply to current chat"}
      </button>
    </div>
  );
}

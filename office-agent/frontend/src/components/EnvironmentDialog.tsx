import { msg, type MsgKey } from "../lib/workspaceCopy";
import { useEffect, useLayoutEffect, useRef, useState, type KeyboardEvent as ReactKeyEvent, type ReactNode, type RefObject } from "react";
import { createPortal } from "react-dom";
import { folderName } from "../lib/folderName";
import { DIALOG_BACKDROP_CLASS } from "../lib/titleBar";
import { createEnvironment, deleteEnvironment, getConfig, getEnvironments, getSecrets, updateEnvironment } from "../lib/rest";
import { ALLOWED_FOLDERS_CHANGED, buildDirEntries, type DirEntry } from "./settings";
import type { Environment, EnvironmentFields, SecretInfo } from "../types/settings";
import { ConfirmDialog } from "./ConfirmDialog";
import { EnvironmentRow, VariablesPage, WorkspaceRulesEntry } from "./environment";
import { FoldersSection, SecretsSection, SitesSection } from "./environment";
import {
  runSummary,
  useMachineLimits,
  useNetworkDraft,
  type MachineLimits,
  type RunSwitches,
} from "./environment";
import { formatEnvText, parseEnvText } from "./environment";
import { ArrowLeftIcon, CloseIcon } from "./icons";
import { ScriptsPage } from "./environment";
import { fieldClass, primaryButtonClass, secondaryButtonClass } from "./settings";

type Page = "main" | "folders" | "sites" | "secrets" | "scripts" | "variables";

const PAGE_TITLES: Record<Page, MsgKey> = {
  main: "edit",
  folders: "allowed",
  sites: "sites",
  secrets: "secrets",
  scripts: "scriptsCommands",
  variables: "variables",
};

function listSummary(names: string[], none: string): string {
  if (names.length === 0) return none;
  const shown = names.slice(0, 3).join(", ");
  return names.length > 3 ? msg("more", { shown, count: names.length - 3 }) : shown;
}

export const DEFAULT_ENVIRONMENT = "default";

const BLANK: EnvironmentFields = {
  name: "",
  folders: [],
  network: { mode: "limited", domains: ["*"] },
  secrets: [],
  variables: {},
  scripts: true,
  commands: true,
  unisolated: false,
};

function usedBy(environment: Environment | null): string {
  if (environment === null) return msg("fresh");
  const tasks = environment.tasks > 0 ? msg("tasks", { count: environment.tasks }) : "";
  if (environment.id === DEFAULT_ENVIRONMENT) return msg("defaultUsed", { tasks });
  return msg("used", { chats: msg("chats", { count: environment.used_by }), tasks });
}

export function whereItsConversationsGo(environment: Environment): string {
  const users = [environment.used_by, environment.tasks].some((n) => n > 0);
  return users ? msg("move") : msg("unused");
}

interface EnvironmentDialogProps {
  /** The environment to edit; null makes a new one. */
  environmentId: string | null;
  /** The gear disappears with the menu. Restore the surviving picker instead. */
  returnFocus?: RefObject<HTMLElement | null>;
  onSaved: (environment: Environment) => void;
  onDeleted?: () => void;
  onClose: () => void;
}

/** One environment: where its conversations work and what they may reach, one page per part.
 * Save keeps every page's edits at once. */
export function EnvironmentDialog(props: EnvironmentDialogProps) {
  const [loaded, setLoaded] = useState<{ environment: Environment | null; secrets: SecretInfo[]; library: DirEntry[] } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const { environmentId, onClose, returnFocus } = props;
  const loading = useRef<HTMLDivElement>(null);

  useLayoutEffect(() => {
    const opener = returnFocus?.current ?? document.activeElement;
    // Keep the background inert across the loading/editor handoff. Later portals
    // (folder chooser, delete confirmation) must still be usable above the editor.
    const background = Array.from(document.body.children).filter(
      (el): el is HTMLElement => el instanceof HTMLElement && !el.inert && !el.contains(loading.current),
    );
    loading.current?.focus();
    for (const el of background) el.inert = true;
    return () => {
      for (const el of background) el.inert = false;
      if (opener instanceof HTMLElement && opener.isConnected) opener.focus({ preventScroll: true });
    };
  }, [returnFocus]);

  useEffect(() => {
    let cancelled = false;
    Promise.all([getEnvironments(), getSecrets(), getConfig()])
      .then(([{ environments }, known, config]) => {
        if (cancelled) return;
        const environment = environments.find((e) => e.id === environmentId) ?? null;
        if (environmentId !== null && environment === null) setError(msg("missing"));
        else setLoaded({ environment, secrets: known.secrets, library: buildDirEntries(config as unknown as Record<string, string | null>) });
      })
      .catch(() => !cancelled && setError(msg("failed")));
    return () => {
      cancelled = true;
    };
  }, [environmentId]);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => event.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  if (loaded === null) {
    return createPortal(
      <div className={EDITOR_BACKDROP_CLASS} onClick={onClose}>
        <div
          ref={loading}
          role="dialog"
          aria-modal="true"
          aria-label={error ?? msg("loading")}
          tabIndex={-1}
          onKeyDown={event => { if (event.key === "Tab") event.preventDefault(); }}
          className="rounded-2xl border border-[var(--border)] bg-[var(--panel-bg)] px-6 py-8 text-sm text-[var(--muted)]"
        >
          {error ?? msg("loadingShort")}
        </div>
      </div>,
      document.body,
    );
  }
  return <EnvironmentEditor {...props} environment={loaded.environment} secrets={loaded.secrets} library={loaded.library} />;
}

/** Every page's edits, kept until Save. */
function useEnvironmentDraft(start: EnvironmentFields) {
  const [name, setName] = useState(start.name);
  const [folders, setFolders] = useState(start.folders);
  const [chosen, setChosen] = useState(new Set(start.secrets));
  const [variablesText, setVariablesText] = useState(() => formatEnvText(start.variables));
  const [run, setRun] = useState<RunSwitches>({
    scripts: start.scripts,
    commands: start.commands,
    unisolated: start.unisolated,
  });
  const network = useNetworkDraft(start.network);
  const snapshot = () => JSON.stringify([name, folders, network.current, [...chosen].sort(), variablesText, run]);
  const [initialSnapshot] = useState(snapshot);
  const fields = (variables: Record<string, string>): EnvironmentFields => ({
    name: name.trim(),
    folders,
    network: network.current,
    secrets: [...chosen],
    variables,
    ...run,
  });
  const dirty = snapshot() !== initialSnapshot;
  return { name, setName, folders, setFolders, chosen, setChosen, variablesText, setVariablesText, run, setRun, network, fields, dirty };
}

type EnvironmentDraft = ReturnType<typeof useEnvironmentDraft>;

function EditorHeader({
  page,
  environment,
  onBack,
  onClose,
}: {
  page: Page;
  environment: Environment | null;
  onBack: () => void;
  onClose: () => void;
}) {
  const iconButton =
    "flex h-8 w-8 shrink-0 items-center justify-center rounded-lg text-[var(--muted)] hover:bg-[var(--card-bg)] hover:text-[var(--fg)]";
  return (
    <div className="flex items-start gap-2 px-6 pb-3 pt-5">
      {page !== "main" && (
        <button type="button" autoFocus aria-label={msg("back")} className={`-ml-2 ${iconButton}`} onClick={onBack}>
          <ArrowLeftIcon className="h-4 w-4" />
        </button>
      )}
      <div className="min-w-0 flex-1">
        <h2 className="text-xl font-semibold leading-tight">
          {page === "main" && !environment ? msg("new") : msg(PAGE_TITLES[page])}
        </h2>
        {page === "main" && <p className="mt-1 truncate text-sm text-[var(--muted)]">{usedBy(environment)}</p>}
      </div>
      <button type="button" aria-label={msg("close")} className={iconButton} onClick={onClose}>
        <CloseIcon className="h-4 w-4" />
      </button>
    </div>
  );
}

function MainPage({
  draft,
  library,
  limits,
  onOpen,
}: {
  draft: EnvironmentDraft;
  library: DirEntry[];
  limits: MachineLimits;
  onOpen: (page: Exclude<Page, "main">) => void;
}) {
  const parsed = parseEnvText(draft.variablesText);
  const variableCount = "variables" in parsed ? Object.keys(parsed.variables).length : 0;
  const access = new Map(library.map((entry) => [entry.path, entry.permission]));
  const more = draft.folders.slice(1).map((folder) => `${folderName(folder)}${access.get(folder) === "read" ? msg("readOnly") : ""}`);
  const { network } = draft;
  const sites = network.mode === "none" ? msg("none") : network.mode === "any" ? msg("any") : listSummary(network.sites, msg("notListed"));
  const summaries: [Exclude<Page, "main">, string][] = [
    ["folders", listSummary(more, msg("none"))],
    ["sites", sites],
    ["secrets", listSummary([...draft.chosen].sort(), msg("none"))],
    ["scripts", runSummary(draft.run, limits)],
    ["variables", variableCount === 0 ? msg("none") : msg("variableCount", { count: variableCount })],
  ];
  return (
    <div className="flex flex-col gap-6">
      <label className="flex flex-col gap-1.5">
        <span className="text-sm font-medium">{msg("name")}</span>
        <input
          autoFocus
          aria-label={msg("workspaceName")}
          className={fieldClass}
          value={draft.name}
          maxLength={60}
          placeholder={msg("example")}
          onChange={(e) => draft.setName(e.target.value)}
        />
      </label>
      <div className="flex flex-col gap-2">
        <FoldersSection part="main" folders={draft.folders} library={library} onChange={draft.setFolders} />
        {summaries.map(([target, value]) => (
          <EnvironmentRow key={target} title={msg(PAGE_TITLES[target])} value={value} onOpen={() => onOpen(target)} />
        ))}
      </div>
    </div>
  );
}

function EditorFooter({
  deletable,
  saving,
  creating,
  onDelete,
  onCancel,
  onSave,
}: {
  deletable: boolean;
  saving: boolean;
  creating: boolean;
  onDelete: (button: HTMLButtonElement) => void;
  onCancel: () => void;
  onSave: () => void;
}) {
  return (
    <div className="flex items-center gap-2 border-t border-[var(--border)] px-6 py-4">
      {deletable && (
        <button
          type="button"
          className="mr-auto rounded-lg px-1 text-sm text-[var(--danger)] hover:underline"
          onClick={event => onDelete(event.currentTarget)}
        >
          {msg("deleteWorkspace")}
        </button>
      )}
      <button type="button" className={`${secondaryButtonClass} ${deletable ? "" : "ml-auto"}`} onClick={onCancel}>
        {msg("cancel")}
      </button>
      <button type="button" className={primaryButtonClass} disabled={saving} onClick={onSave}>
        {saving ? msg("saving") : creating ? msg("create") : msg("update")}
      </button>
    </div>
  );
}

// One height on every page, the main page's, so moving between pages does not make the dialog jump;
// a longer page (many sites or folders) scrolls inside it.
// The editor stays clear of the desktop title bar like every dialog, but without the dim.
const EDITOR_BACKDROP_CLASS = DIALOG_BACKDROP_CLASS.replace(" bg-black/40", "");

const dialogClass =
  "flex h-[min(45rem,100%)] w-full max-w-[42.5rem] flex-col overflow-hidden rounded-2xl border border-[var(--border)] bg-[var(--panel-bg)] shadow-[var(--shadow)]";

function EditorPage({
  page, environment,
  draft,
  secrets,
  library,
  limits,
  onOpen,
}: {
  page: Page;
  environment: Environment | null;
  draft: ReturnType<typeof useEnvironmentDraft>;
  secrets: SecretInfo[];
  library: DirEntry[];
  limits: ReturnType<typeof useMachineLimits>;
  onOpen: (page: Page) => void;
}) {
  return (
    <>
      {page === "main" && <MainPage draft={draft} library={library} limits={limits} onOpen={onOpen} />}
      {page === "main" && environment && <div className="mt-3"><WorkspaceRulesEntry id={environment.id} name={environment.name} dirty={draft.dirty} /></div>}
      {page === "folders" && <FoldersSection part="more" folders={draft.folders} library={library} onChange={draft.setFolders} />}
      {page === "sites" && <SitesSection network={draft.network} secrets={secrets} chosen={draft.chosen} />}
      {page === "secrets" && <SecretsSection secrets={secrets} chosen={draft.chosen} onChange={draft.setChosen} />}
      {page === "scripts" && <ScriptsPage run={draft.run} limits={limits} onChange={draft.setRun} />}
      {page === "variables" && <VariablesPage text={draft.variablesText} onChange={draft.setVariablesText} />}
    </>
  );
}

async function saveWorkspace(environment: Environment | null, fields: EnvironmentFields) {
  if (!environment) return createEnvironment(fields);
  const changed = Object.fromEntries(Object.entries(fields).filter(([key, value]) =>
    JSON.stringify(environment[key as keyof EnvironmentFields]) !== JSON.stringify(value)));
  const result = await updateEnvironment(environment.id, changed);
  return "warning" in result && result.warning ? { error: result.warning } : result;
}

// The dialog itself is a neutral stop before Close. Going back from the name
// twice must not put Enter on a background action or the Update button.
function cycleWorkspaceFocus(event: ReactKeyEvent<HTMLDivElement>) {
  const dialog = event.currentTarget;
  if (event.key !== "Tab" || !dialog.contains(event.target as Node)) return;
  const last = Array.from(dialog.querySelectorAll<HTMLButtonElement>("button:enabled")).at(-1);
  if (!last) return;
  if (event.shiftKey ? event.target === dialog : event.target === last) {
    event.preventDefault();
    (event.shiftKey ? last : dialog).focus({ preventScroll: true });
  }
}

// A stray press beside a dirty editor should neither move focus nor discard the draft.
function WorkspaceBackdrop({ dirty, onClose, children }: {
  dirty: boolean;
  onClose: () => void;
  children: ReactNode;
}) {
  return (
    <div
      className={EDITOR_BACKDROP_CLASS}
      onMouseDown={event => { if (dirty && event.target === event.currentTarget) event.preventDefault(); }}
      onClick={event => { if (!dirty && event.target === event.currentTarget) onClose(); }}
    >
      {children}
    </div>
  );
}

// ConfirmDialog portals to the body. Its description anchors this focus scope
// to the workspace confirmation without changing any other confirmation.
function useWorkspaceDeleteFocus() {
  const [trigger, setTrigger] = useState<HTMLButtonElement | null>(null);
  const description = useRef<HTMLSpanElement>(null);
  useLayoutEffect(() => {
    const dialog = description.current?.closest('[role="dialog"]');
    if (!trigger || !dialog) return;
    const [cancel, confirm] = dialog.querySelectorAll("button");
    cancel.focus();
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.stopPropagation();
        setTrigger(null);
      } else if (event.key === "Tab") {
        event.preventDefault();
        (document.activeElement === cancel ? confirm : cancel).focus();
      }
    };
    window.addEventListener("keydown", onKey, true);
    return () => {
      window.removeEventListener("keydown", onKey, true);
      if (trigger.isConnected) trigger.focus({ preventScroll: true });
    };
  }, [trigger]);
  return { trigger, setTrigger, description };
}

function EnvironmentEditor({
  environment,
  secrets,
  library,
  onSaved,
  onDeleted,
  onClose,
}: EnvironmentDialogProps & { environment: Environment | null; secrets: SecretInfo[]; library: DirEntry[] }) {
  const [page, setPage] = useState<Page>("main");
  const draft = useEnvironmentDraft(environment ?? BLANK);
  const limits = useMachineLimits();
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const deletion = useWorkspaceDeleteFocus();
  const deletable = environment !== null && environment.id !== DEFAULT_ENVIRONMENT;

  const save = async () => {
    const parsed = parseEnvText(draft.variablesText);
    if ("error" in parsed) {
      setError(parsed.error);
      setPage("variables");
      return;
    }
    const variables = parsed.variables;
    if (!draft.name.trim()) {
      setError(msg("required"));
      setPage("main");
      return;
    }
    setSaving(true);
    setError(null);
    const fields = draft.fields(variables);
    const result = await saveWorkspace(environment, fields);
    setSaving(false);
    if ("error" in result) {
      setError(result.error);
      return;
    }
    // Saving can add folders to Allowed folders; an open Settings reloads them before it saves its own copy.
    window.dispatchEvent(new Event(ALLOWED_FOLDERS_CHANGED));
    onSaved(result);
    onClose();
  };

  const remove = async () => {
    if (!environment) return;
    const result = await deleteEnvironment(environment.id);
    deletion.setTrigger(null);
    if ("error" in result) {
      setError(result.error);
      return;
    }
    onDeleted?.();
    onClose();
  };

  return createPortal(
    <WorkspaceBackdrop dirty={draft.dirty} onClose={onClose}>
      <div
        role="dialog"
        aria-modal="true"
        tabIndex={0}
        inert={!!deletion.trigger}
        onKeyDown={cycleWorkspaceFocus}
        aria-label={environment ? msg("edit") : msg("new")}
        className={dialogClass}
        onClick={(e) => e.stopPropagation()}
      >
        <EditorHeader page={page} environment={environment} onBack={() => setPage("main")} onClose={onClose} />
        <div className="min-h-0 flex-1 overflow-y-auto px-6 pb-5 pt-1">
          <EditorPage page={page} environment={environment} draft={draft} secrets={secrets} library={library} limits={limits} onOpen={setPage} />
          {error && (
            <p role="alert" className="pt-4 text-sm text-[var(--danger)]">
              {error}
            </p>
          )}
        </div>
        {environment && <p className="px-6 pb-3 text-xs text-[var(--muted)]">{msg("updated")}</p>}
        <EditorFooter
          deletable={deletable}
          saving={saving}
          creating={environment === null}
          onDelete={deletion.setTrigger}
          onCancel={onClose}
          onSave={() => void save()}
        />
      </div>
      {deletion.trigger && environment && (
        <ConfirmDialog
          title={msg("deletePrompt", { name: environment.name })}
          description={<span ref={deletion.description}>{whereItsConversationsGo(environment)}</span>}
          confirmLabel={msg("delete")}
          onCancel={() => deletion.setTrigger(null)}
          onConfirm={() => void remove()}
        />
      )}
    </WorkspaceBackdrop>,
    document.body,
  );
}

import { filesCopy } from "../../lib/filesCopy";
import { type KeyboardEvent as ReactKeyboardEvent, useEffect, useEffectEvent, useRef, useState } from "react";
import { saveBlob } from "../../lib/slides";
import { SCHEDULED_THREAD_PREFIX } from "../../lib/nav";
import { readStored, writeStored } from "../../lib/storage";
import { useClickOutside } from "../../lib/useClickOutside";
import { isViewable } from "../../lib/viewers";
import { currentFileDownloadUrl, openThreadFile } from "../../lib/rest";
import {
  appPath,
  baseName,
  closeTab,
  type FileRef,
  fileKind,
  getRoots,
  hasSource,
  keepTab,
  NO_TABS,
  openTab,
  previewAvailability,
  refKey,
  sameRef,
  type Tabs,
  type WorkspaceRoot,
} from "../../lib/workspaceFiles";
import { useDockPanel } from "../dock";
import { CheckIcon, CloseIcon, CodeIcon, EyeIcon, MoreIcon, SearchIcon } from "../icons";
import { itemClass, menuClass } from "../menuStyle";
import { PinIcon } from "../dock";
import { CollapseAllIcon, TreeToggleIcon } from "./fileIcons";
import { ConversationFiles } from "./ConversationFiles";
import { FilePreview } from "./FilePreview";
import { FileTree } from "./FileTree";

const TREE_KEY = "coscribe.files.tree";
const WRAP_KEY = "coscribe.files.wrap";

/** The panel's own view settings, kept in the browser: whether the tree shows and long lines wrap. */
function useViewSettings() {
  const [treeOpen, setTreeOpen] = useState(() => readStored(TREE_KEY) !== "closed");
  const [wrap, setWrap] = useState(() => readStored(WRAP_KEY) !== "off");
  const [findKey, setFindKey] = useState(0);
  const showTree = (open: boolean) => {
    setTreeOpen(open);
    writeStored(TREE_KEY, open ? "open" : "closed");
  };
  // While the panel is open, Ctrl+P finds a file, as in an editor, rather than printing the app.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (!(e.ctrlKey || e.metaKey) || e.shiftKey || e.altKey || e.key.toLowerCase() !== "p") return;
      e.preventDefault();
      showTree(true);
      setFindKey((k) => k + 1);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });
  return {
    treeOpen,
    showTree,
    wrap,
    setWrap: (on: boolean) => {
      setWrap(on);
      writeStored(WRAP_KEY, on ? "on" : "off");
    },
    findKey,
    goToFile: () => {
      showTree(true);
      setFindKey((k) => k + 1);
    },
  };
}
type ViewSettings = ReturnType<typeof useViewSettings>;
const iconButton = (on: boolean) =>
  `flex h-8 w-8 shrink-0 items-center justify-center rounded-lg ${on ? "bg-[var(--card-bg)] text-[var(--fg)]" : "text-[var(--muted)] hover:bg-[var(--card-bg)] hover:text-[var(--fg)]"}`;

function useWorkspaceRoots(threadId: string, refreshKey: string) {
  const [roots, setRoots] = useState<WorkspaceRoot[] | null>(null);
  const [rootsError, setRootsError] = useState<string | null>(null);
  useEffect(() => {
    let cancelled = false;
    void getRoots(threadId)
      .then((r) => {
        if (cancelled) return;
        setRoots(r);
        setRootsError(null);
      })
      .catch((e: Error) => !cancelled && setRootsError(e.message));
    return () => {
      cancelled = true;
    };
  }, [threadId, refreshKey]);
  return { roots, rootsError };
}

type FilesPanelProps = { threadId: string; refreshKey: string; onView: (path: string) => boolean; onPreview?: (threadId: string, path: string | null) => void };

export function FilesPanel(props: FilesPanelProps) {
  return <ThreadFiles key={props.threadId} {...props} />;
}

function ThreadFiles({ threadId, refreshKey, onView, onPreview }: FilesPanelProps) {
  const dock = useDockPanel();
  const { roots, rootsError } = useWorkspaceRoots(threadId, refreshKey);
  const [tabs, setTabs] = useState<Tabs>(NO_TABS);
  const [sourceOf, setSourceOf] = useState<Set<string>>(new Set());
  const view = useViewSettings();
  const { treeOpen, showTree } = view;
  const isRun = threadId.startsWith(SCHEDULED_THREAD_PREFIX);
  const [fileScope, setFileScope] = useState<"workspace" | "conversation">(isRun ? "conversation" : "workspace");
  const [expanded, setExpanded] = useState<Set<string>>(new Set());

  const active = tabs.active;
  const kind = active ? fileKind(active.path) : null;
  const availability = kind ? previewAvailability(kind, active?.size) : "inline";
  const preview = active && roots && availability === "inline" && kind !== "binary" && kind !== "office"
    ? appPath(roots, active) : null;
  const report = useEffectEvent((id: string, path: string | null) => onPreview?.(id, path));
  useEffect(() => {
    report(threadId, preview);
    return () => report(threadId, null);
  }, [threadId, preview]);
  const source = !!active && kind !== null && hasSource(kind) && sourceOf.has(refKey(active));
  const toggleSource = () => {
    if (!active) return;
    const next = new Set(sourceOf);
    if (next.has(refKey(active))) next.delete(refKey(active));
    else next.add(refKey(active));
    setSourceOf(next);
  };

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex h-12 shrink-0 items-center gap-1 px-2" {...dock.headerProps}>
        <div role="tablist" onKeyDown={moveFileTabFocus} className="flex min-w-0 flex-1 items-center gap-1 overflow-x-auto">
          {tabs.open.length === 0 && <span className="px-2 text-[15px]">{filesCopy("files")}</span>}
          {tabs.open.map(({ ref, kept }) => (
            <FileTab
              key={refKey(ref)}
              name={baseName(ref.path)}
              title={ref.path}
              selected={sameRef(ref, active)}
              kept={kept}
              onSelect={() => setTabs((t) => openTab(t, ref))}
              onKeep={() => setTabs((t) => keepTab(t, ref))}
              onClose={() => setTabs((t) => closeTab(t, ref))}
            />
          ))}
        </div>
        {dock.controls}
      </div>
      <div className="flex h-12 shrink-0 items-center gap-1 border-y border-[var(--border)] px-3">
        <Breadcrumb roots={roots} file={active} />
        {active && kind && hasSource(kind) && (
          <button type="button" title={source ? filesCopy("preview") : filesCopy("source")} aria-pressed={source} className={iconButton(source)} onClick={toggleSource}>
            {source ? <EyeIcon className="h-[18px] w-[18px]" /> : <CodeIcon className="h-[18px] w-[18px]" />}
          </button>
        )}
        {treeOpen && fileScope === "workspace" && (
          <button type="button" title={filesCopy("collapse")} className={iconButton(false)} onClick={() => setExpanded(new Set())}>
            <CollapseAllIcon className="h-[18px] w-[18px]" />
          </button>
        )}
        <button type="button" title={treeOpen ? filesCopy("hideList") : filesCopy("showList")} aria-pressed={treeOpen} className={iconButton(treeOpen)} onClick={() => showTree(!treeOpen)}>
          <TreeToggleIcon className="h-[18px] w-[18px]" />
        </button>
        <FileMenu key={JSON.stringify([threadId, active?.root, active?.path])} threadId={threadId} path={active && roots ? appPath(roots, active) : null} previewAllowed={availability !== "too-large"} onView={onView} view={view} onCollapse={() => setExpanded(new Set())} />
      </div>
      <div className="flex min-h-0 flex-1">
        <div className="min-h-0 min-w-0 flex-1">
          {active && kind && roots && availability !== "inline" ? (
            <div className="flex h-full items-center justify-center px-6 text-center text-sm text-[var(--muted)]">
              <NoPreview threadId={threadId} path={appPath(roots, active)} onView={onView} availability={availability} />
            </div>
          ) : active && kind ? (
            <FilePreview
              key={refKey(active)}
              threadId={threadId}
              file={active}
              kind={kind}
              path={roots ? appPath(roots, active) : undefined}
              source={source}
              wrap={view.wrap}
              refreshKey={refreshKey}
              fallback={roots && <NoPreview threadId={threadId} path={appPath(roots, active)} onView={onView} />}
            />
          ) : (
            <div className="flex h-full items-center justify-center px-6 text-center text-sm text-[var(--muted)]">
              {rootsError ?? filesCopy("pick")}
            </div>
          )}
        </div>
        {treeOpen && roots && (
          <TreePane isRun={isRun} scope={fileScope} onScope={setFileScope} findKey={view.findKey} threadId={threadId} roots={roots} refreshKey={refreshKey} expanded={expanded} onExpanded={setExpanded} selected={active} onOpen={(ref, keep) => setTabs((t) => openTab(t, ref, keep))} />
        )}
      </div>
    </div>
  );
}

function TreePane({ findKey, scope, onScope, isRun, ...props }: Omit<Parameters<typeof FileTree>[0], "filter"> & {
  findKey: number;
  isRun: boolean;
  scope: "workspace" | "conversation";
  onScope: (scope: "workspace" | "conversation") => void;
}) {
  const [filter, setFilter] = useState("");
  const input = useRef<HTMLInputElement>(null);
  useEffect(() => {
    if (findKey > 0) input.current?.focus();
  }, [findKey]);
  return (
    <div className="flex w-[42%] min-w-[220px] max-w-[420px] shrink-0 flex-col border-l border-[var(--border)]">
      <select
        aria-label={filesCopy("scope")}
        value={scope}
        onChange={(e) => onScope(e.target.value === "conversation" ? "conversation" : "workspace")}
        className="mx-3 mt-3 h-8 shrink-0 rounded-lg border border-[var(--border)] bg-[var(--field-bg)] px-2 text-sm"
      >
        <option value="workspace">{filesCopy("workspace")}</option>
        <option value="conversation">{isRun ? filesCopy("run") : filesCopy("conversation")}</option>
      </select>
      <label className="m-3 flex h-10 shrink-0 items-center gap-2 rounded-xl border border-[var(--border)] px-3 focus-within:border-[var(--accent)]">
        <SearchIcon className="h-4 w-4 shrink-0 text-[var(--muted)]" />
        <input
          ref={input}
          value={filter}
          onChange={(e) => setFilter(e.target.value)}
          onKeyDown={(e) => e.key === "Escape" && setFilter("")}
          placeholder={filesCopy("filterHint")}
          aria-label={filesCopy("filter")}
          className="min-w-0 flex-1 bg-transparent text-[15px] outline-none placeholder:text-[var(--muted)]"
        />
      </label>
      <div className="min-h-0 flex-1 overflow-y-auto">
        {scope === "conversation" ? (
          <ConversationFiles isRun={isRun} threadId={props.threadId} roots={props.roots} refreshKey={props.refreshKey} selected={props.selected} onOpen={props.onOpen} filter={filter} />
        ) : <FileTree {...props} filter={filter} />}
      </div>
    </div>
  );
}

// Only the tab itself owns navigation; its pin/close buttons keep their normal keys.
function moveFileTabFocus(event: ReactKeyboardEvent<HTMLDivElement>) {
  if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
  const tabs = Array.from(event.currentTarget.querySelectorAll<HTMLElement>(':scope > [role="tab"]'));
  const current = tabs.findIndex((tab) => tab === event.target);
  if (current < 0) return;
  let next: number;
  switch (event.key) {
    case "ArrowLeft": next = (current + tabs.length - 1) % tabs.length; break;
    case "ArrowRight": next = (current + 1) % tabs.length; break;
    case "Home": next = 0; break;
    case "End": next = tabs.length - 1; break;
    default: return;
  }
  event.preventDefault();
  tabs[next].focus();
}

function FileTab(props: { name: string; title: string; selected: boolean; kept: boolean; onSelect: () => void; onKeep: () => void; onClose: () => void }) {
  const { name, title, selected, kept, onSelect, onKeep, onClose } = props;
  return (
    <div
      role="tab"
      aria-selected={selected}
      tabIndex={selected ? 0 : -1}
      onFocus={(event) => { if (!selected && event.target === event.currentTarget) onSelect(); }}
      title={title}
      className={`group flex h-9 shrink-0 cursor-default items-center gap-1 rounded-xl pl-3 pr-1 text-[15px] focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-current ${selected ? "bg-[var(--card-bg)]" : "hover:bg-[var(--card-bg)]"}`}
      onClick={onSelect}
      onDoubleClick={onKeep}
    >
      <span className={`max-w-[180px] truncate ${kept ? "" : "italic"}`}>{name}</span>
      {selected && (
        <button type="button" title={kept ? filesCopy("replaceTab") : filesCopy("keepTab")} aria-pressed={kept} className="flex h-6 w-6 items-center justify-center rounded-md text-[var(--muted)] hover:text-[var(--fg)]" onClick={(e) => { e.stopPropagation(); onKeep(); }}>
          <PinIcon className={`h-3.5 w-3.5 ${kept ? "fill-current" : ""}`} />
        </button>
      )}
      <button type="button" title={filesCopy("close")} className="flex h-6 w-6 items-center justify-center rounded-md text-[var(--muted)] hover:text-[var(--fg)]" onClick={(e) => { e.stopPropagation(); onClose(); }}>
        <CloseIcon className="h-4 w-4" />
      </button>
    </div>
  );
}

function Breadcrumb({ roots, file }: { roots: WorkspaceRoot[] | null; file: FileRef | null }) {
  if (!file) return <span className="min-w-0 flex-1" />;
  const parts = file.path.split("/");
  const shown = roots && roots.length > 1 ? [roots[file.root]?.name ?? "", ...parts] : parts;
  return (
    <span className="min-w-0 flex-1 truncate text-[15px] text-[var(--muted)]" title={file.path}>
      {shown.map((part, i) => (
        <span key={i}>
          {i > 0 && <span className="px-1">/</span>}
          <span className={i === shown.length - 1 ? "text-[var(--fg)]" : ""}>{part}</span>
        </span>
      ))}
    </span>
  );
}

function FileMenu(props: { threadId: string; path: string | null; previewAllowed: boolean; onView: (path: string) => boolean; view: ViewSettings; onCollapse: () => void }) {
  const { threadId, path, previewAllowed, onView, view, onCollapse } = props;
  const [open, setOpen] = useState(false);
  const [failure, setFailure] = useState<"" | "missingDownload" | "failedDownload">("");
  async function download(file: string) {
    try {
      // Check the same response we save. The file can move between a HEAD and a GET.
      const response = await fetch(currentFileDownloadUrl(threadId, file), { cache: "no-store" });
      if (response.status === 404) {
        setFailure("missingDownload");
        return;
      }
      if (!response.ok) throw new Error("Download failed");
      saveBlob(await response.blob(), baseName(file.replaceAll("\\", "/")));
    } catch {
      setFailure("failedDownload");
    }
  }
  const ref = useRef<HTMLDivElement>(null);
  useClickOutside(ref, () => setOpen(false), open);
  const item = (label: string, action: () => void, end?: React.ReactNode) => (
    <button type="button" role="menuitem" className={itemClass} onClick={() => { setOpen(false); action(); }}>
      <span className="flex-1">{label}</span>
      {end}
    </button>
  );
  const check = (on: boolean) => on && <CheckIcon className="h-4 w-4 text-[var(--accent)]" />;
  const hint = (keys: string) => <span className="text-xs text-[var(--muted)]">{keys}</span>;
  const line = <div className="my-1 border-t border-[var(--border)]" />;
  return (
    <div ref={ref} className="relative">
      <button type="button" title={filesCopy("more")} aria-expanded={open} className={iconButton(open)} onClick={() => { setFailure(""); setOpen(!open); }}>
        <MoreIcon className="h-[18px] w-[18px]" />
      </button>
      {failure && !open && (
        <div role="alert" className={`${menuClass} absolute right-0 top-9 flex w-64 items-start gap-2 px-3 py-2`}>
          {filesCopy(failure)}
          <button type="button" aria-label={filesCopy("dismissDownload")} onClick={() => setFailure("")}>
            <CloseIcon className="h-4 w-4" />
          </button>
        </div>
      )}
      {open && (
        <div role="menu" className={`${menuClass} absolute right-0 top-9 w-64`}>
          {item(filesCopy("goToFile"), view.goToFile, hint("Ctrl+P"))}
          {line}
          {item(filesCopy("showList"), () => view.showTree(!view.treeOpen), check(view.treeOpen))}
          {item(filesCopy("collapseAll"), onCollapse)}
          {line}
          {item(filesCopy("wrap"), () => view.setWrap(!view.wrap), check(view.wrap))}
          {path && (
            <>
              {line}
              {previewAllowed && isViewable(path) && item(filesCopy("viewer"), () => onView(path))}
              {item(filesCopy("openApp"), () => void openThreadFile(threadId, path, false, true))}
              {item(filesCopy("showFolder"), () => void openThreadFile(threadId, path, true, true))}
              {item(filesCopy("copyPath"), () => void navigator.clipboard.writeText(path))}
              {item(filesCopy("download"), () => void download(path))}
            </>
          )}
        </div>
      )}
    </div>
  );
}

function NoPreview({ threadId, path, onView, availability = "inline" }: {
  threadId: string; path: string; onView: (path: string) => boolean; availability?: ReturnType<typeof previewAvailability>;
}) {
  const link = "rounded-lg border border-[var(--border)] px-3 py-1.5 text-[var(--fg)] hover:bg-[var(--card-bg)]";
  return (
    <span className="flex flex-col items-center gap-3">
      <span>{availability === "defer" ? filesCopy("slow") :
        availability === "too-large" ? filesCopy("overLimit") : filesCopy("noPreview")}</span>
      <span className="flex gap-2">
        {availability !== "too-large" && isViewable(path) && <button type="button" className={link} onClick={() => onView(path)}>{filesCopy("viewer")}</button>}
        <button type="button" className={link} onClick={() => void openThreadFile(threadId, path, false, true)}>{filesCopy("openApp")}</button>
      </span>
    </span>
  );
}

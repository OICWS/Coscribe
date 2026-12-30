import { panelsCopy } from "../../lib/panelsCopy";
import { filesCopy } from "../../lib/filesCopy";
import { type KeyboardEvent, useCallback, useContext, useEffect, useEffectEvent, useLayoutEffect, useRef, useState } from "react";
import { ViewerAdopted } from "../../lib/useOpenFile";
import { saveBlob } from "../../lib/slides";
import { SCHEDULED_THREAD_PREFIX } from "../../lib/nav";
import { readStored, writeStored } from "../../lib/storage";
import { useClickOutside } from "../../lib/useClickOutside";
import { isViewable } from "../../lib/viewers";
import { currentFileDownloadUrl, openThreadFile } from "../../lib/rest";
import {
  appPath,
  baseName,
  type FileRef,
  fileKind,
  getRoots,
  hasSource,
  keepTab,
  NO_TABS,
  previewAvailability,
  refKey,
  sameRef,
  type WorkspaceRoot,
} from "../../lib/workspaceFiles";
import { PinIcon, useDockPanel } from "../dock";
import { CheckIcon, CloseIcon, CodeIcon, EyeIcon, LayoutColumnsIcon, MoreIcon, SearchIcon } from "../icons";
import { itemClass, menuClass } from "../menuStyle";
import { useTabContextMenu } from "../dock";
import { closeFile, closeFiles, moveFileTab, openFile, toggleComparison, type FileTabs } from "./comparison";
import { CollapseAllIcon, FileIcon, TreeToggleIcon } from "./fileIcons";
import { ConversationFiles } from "./ConversationFiles";
import { FilePreview } from "./FilePreview";
import { FileTree } from "./FileTree";

const TREE_KEY = "coscribe.files.tree";
const WRAP_KEY = "coscribe.files.wrap";

/** The panel's own view settings, kept in the browser: whether the tree shows and long lines wrap. */
function useViewSettings(hidden: boolean, comparing: boolean) {
  const [treeOpen, setTreeOpen] = useState(() => readStored(TREE_KEY) !== "closed");
  const [compareTree, setCompareTree] = useState(false);
  const [wrap, setWrap] = useState(() => readStored(WRAP_KEY) !== "off");
  const [findKey, setFindKey] = useState(0);
  const showTree = (open: boolean) => {
    if (comparing) return setCompareTree(open);
    setTreeOpen(open);
    writeStored(TREE_KEY, open ? "open" : "closed");
  };
  // While the panel is open, Ctrl+P finds a file, as in an editor, rather than printing the app.
  useEffect(() => {
    if (hidden) return;
    const onKey = (e: globalThis.KeyboardEvent) => {
      if (!(e.ctrlKey || e.metaKey) || e.shiftKey || e.altKey || e.key.toLowerCase() !== "p") return;
      e.preventDefault();
      showTree(true);
      setFindKey((k) => k + 1);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });
  return {
    treeOpen: comparing ? compareTree : treeOpen,
    startComparison: (choose: boolean) => {
      setCompareTree(choose);
      if (choose) setFindKey((k) => k + 1);
    },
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

function useFileTabs(hidden: boolean) {
  const [tabs, setTabs] = useState<FileTabs>(NO_TABS);
  const [sourceOf, setSourceOf] = useState<Set<string>>(new Set());
  const comparing = !!tabs.pair;
  const choosing = tabs.pair?.[1] === null;
  const view = useViewSettings(hidden, comparing);
  const active = tabs.active;
  const select = (file: FileRef, keep = false) => {
    if (choosing && !sameRef(active, file)) view.showTree(false);
    setTabs((prev) => openFile(prev, file, keep));
  };
  const compare = () => {
    if (!comparing) view.startComparison(tabs.open.length === 1);
    setTabs(toggleComparison);
  };
  const toggleSource = () => {
    if (!active) return;
    const next = new Set(sourceOf);
    if (next.has(refKey(active))) next.delete(refKey(active));
    else next.add(refKey(active));
    setSourceOf(next);
  };
  const pin = (file: FileRef) => setTabs((t) => ({ ...t, open: keepTab(t, file).open }));
  const close = (file: FileRef) => setTabs((t) => closeFile(t, file));
  const menu = useTabContextMenu({
    ids: tabs.open.map(({ ref }) => refKey(ref)),
    onClose: (ids) => setTabs((t) => closeFiles(t, ids)),
    onMove: (id, direction) => setTabs((t) => moveFileTab(t, id, direction)),
    disabled: hidden,
  });
  return { tabs, active, comparing, choosing, view, sourceOf, select, compare, toggleSource, pin, close, menu };
}

function CompareButton({ comparing, onClick }: { comparing: boolean; onClick: () => void }) {
  const label = comparing ? panelsCopy("tabExitSplitView") : panelsCopy("tabCompareFiles");
  return (
    <button
      type="button"
      title={label}
      aria-label={label}
      aria-pressed={comparing}
      className={`flex h-8 shrink-0 items-center gap-1.5 rounded-lg px-2 text-[13px] font-medium ${comparing ? "bg-[var(--accent-soft)] text-[var(--accent-ink)]" : "hover:bg-[var(--card-bg)]"}`}
      onClick={onClick}
    >
      <LayoutColumnsIcon className="h-[18px] w-[18px]" />
      <span className="hidden @[22rem]/files:inline">{comparing ? panelsCopy("tabExitSplit") : panelsCopy("tabCompare")}</span>
    </button>
  );
}

function ThreadFiles({ threadId, refreshKey, onView, onPreview }: FilesPanelProps) {
  const dock = useDockPanel();
  const { roots, rootsError } = useWorkspaceRoots(threadId, refreshKey);
  const { tabs, active, comparing, choosing, view, sourceOf, select, compare, toggleSource, pin, close, menu } = useFileTabs(dock.hidden);
  const { treeOpen, showTree } = view;
  const isRun = threadId.startsWith(SCHEDULED_THREAD_PREFIX);
  const [fileScope, setFileScope] = useState<"workspace" | "conversation">(isRun ? "conversation" : "workspace");
  const [expanded, setExpanded] = useState<Set<string>>(new Set());
  const kind = active ? fileKind(active.path) : null;
  const availability = kind ? previewAvailability(kind, active?.size) : "inline";
  const preview = active && roots && availability === "inline" && kind !== "binary" && kind !== "office"
    ? appPath(roots, active) : null;
  const report = useEffectEvent((id: string, path: string | null) => onPreview?.(id, path));
  // Select the path before the preview publishes its loaded revision in a passive effect.
  useLayoutEffect(() => {
    report(threadId, preview);
    return () => report(threadId, null);
  }, [threadId, preview]);
  const source = !!active && sourceOf.has(refKey(active));

  return (
    <div className="@container/files flex h-full min-h-0 flex-col">
      <div hidden={dock.tabbed && tabs.open.length === 0} className="flex h-12 shrink-0 items-center gap-1 px-2" {...dock.headerProps}>
        <div role="tablist" aria-label={panelsCopy("tabOpenFiles")} className="flex h-full min-w-0 flex-1 items-center gap-1 overflow-x-auto [scrollbar-width:thin]">
          {tabs.open.length === 0 && <span className="px-2 text-sm">{panelsCopy("files")}</span>}
          {tabs.open.map(({ ref, kept }, index) => (
            <FileTab
              key={refKey(ref)}
              file={ref}
              index={index}
              menu={menu}
              selected={sameRef(ref, active)}
              kept={kept}
              onSelect={() => select(ref)}
              onKeep={() => pin(ref)}
              onClose={() => close(ref)}
            />
          ))}
        </div>
        {dock.controls}
      </div>
      {menu.popup}
      <div className="flex h-12 shrink-0 items-center gap-1 border-y border-[var(--border)] px-3">
        <Breadcrumb roots={roots} file={active} />
        {active && <CompareButton comparing={comparing} onClick={compare} />}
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
      <div className="flex min-h-0 flex-1 flex-col @[544px]/files:flex-row">
        <div className={`@container/previews min-h-0 min-w-0 flex-1 ${!active && treeOpen && roots && !rootsError ? "hidden @[544px]/files:block" : ""}`}>
          {active ? (
            <div className={comparing ? "grid h-full grid-cols-1 grid-rows-2 gap-px bg-[var(--border)] @[640px]/previews:grid-cols-2 @[640px]/previews:grid-rows-1" : "h-full"}>
              {(tabs.pair ?? [active]).map((file) => file ? (
                <PreviewPane
                  key={refKey(file)}
                  file={file}
                  threadId={threadId}
                  roots={roots}
                  refreshKey={refreshKey}
                  source={sourceOf.has(refKey(file))}
                  wrap={view.wrap}
                  onView={onView}
                  selected={sameRef(active, file)}
                  select={comparing ? () => select(file) : undefined}
                />
              ) : (
                <button key="choose" type="button" onClick={view.goToFile} className="flex flex-col items-center justify-center gap-2 bg-[var(--panel-bg)] p-2 text-sm text-[var(--muted)] hover:text-[var(--fg)]">
                  <SearchIcon className="h-5 w-5" />
                  {panelsCopy("tabChooseASecondFile")}
                </button>
              ))}
            </div>
          ) : (
            <div className="flex h-full items-center justify-center px-6 text-center text-sm text-[var(--muted)]">
              {rootsError ?? filesCopy("pick")}
            </div>
          )}
        </div>
        {treeOpen && roots && (
          <TreePane key={choosing ? "pick" : "browse"} isRun={isRun} scope={fileScope} onScope={setFileScope} findKey={view.findKey} threadId={threadId} roots={roots} refreshKey={refreshKey} expanded={expanded} onExpanded={setExpanded} selected={active} onOpen={select} />
        )}
      </div>
    </div>
  );
}

// HTML and PDF clicks stay inside the frame. A focus change between two
// frames doesn't blur the parent window a second time.
function useFrameFocus(select: (() => void) | undefined) {
  // PDF mounts its iframe after fetching the bytes, without a pane render.
  return useCallback((frame: HTMLIFrameElement | null) => {
    if (!frame || !select) return;
    const listen = () => frame.contentDocument?.defaultView?.addEventListener("focus", select);
    const onBlur = () => {
      if (document.activeElement === frame) select();
    };
    listen();
    frame.addEventListener("load", listen);
    window.addEventListener("blur", onBlur);
    return () => {
      frame.contentDocument?.defaultView?.removeEventListener("focus", select);
      frame.removeEventListener("load", listen);
      window.removeEventListener("blur", onBlur);
    };
  }, [select]);
}

function PreviewPane({ threadId, file, roots, source, wrap, refreshKey, onView, selected, select }: FilesPanelProps & {
  file: FileRef;
  roots: WorkspaceRoot[] | null;
  source: boolean;
  wrap: boolean;
  selected: boolean;
  select?: () => void;
}) {
  const kind = fileKind(file.path);
  const availability = previewAvailability(kind, file.size);
  const path = roots ? appPath(roots, file) : undefined;
  const focus = selected ? undefined : select;
  const frameRef = useFrameFocus(focus);
  const adopt = useContext(ViewerAdopted);
  return (
    <div
      role={select ? "region" : undefined}
      aria-label={select ? panelsCopy("tabPreviewPath", { path: file.path }) : undefined}
      className="flex h-full min-h-0 min-w-0 flex-col overflow-hidden bg-[var(--panel-bg)]"
      onPointerDownCapture={focus}
      onFocusCapture={focus}
    >
      {select && (
        <button
          type="button"
          title={path ?? file.path}
          aria-label={panelsCopy("tabSelectPath", { path: file.path })}
          aria-pressed={selected}
          onClick={focus}
          className={`shrink-0 truncate border-b border-[var(--border)] px-3 py-1.5 text-left text-[13px] font-medium ${selected ? "bg-[var(--accent-soft)] text-[var(--accent-ink)]" : "text-[var(--muted)] hover:bg-[var(--card-bg)]"}`}
        >
          {baseName(file.path)}
        </button>
      )}
      <div className="min-h-0 flex-1 overflow-auto">
        {path && availability !== "inline" ? (
          <div className="flex min-h-full items-center justify-center p-3 text-center text-sm text-[var(--muted)]">
            <NoPreview threadId={threadId} path={path} onView={onView} availability={availability} />
          </div>
        ) : (
          // Changing the provider replays useViewerContent for the selected pane without remounting it.
          <ViewerAdopted.Provider value={selected ? adopt : undefined}>
            <FilePreview
              frameRef={frameRef}
              threadId={threadId}
              file={file}
              kind={kind}
              path={path}
              source={source}
              wrap={wrap}
              refreshKey={refreshKey}
              fallback={path && <NoPreview threadId={threadId} path={path} onView={onView} />}
            />
          </ViewerAdopted.Provider>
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
    <div className={`flex min-h-0 flex-col overflow-auto border-[var(--border)] ${props.selected ? "h-[min(34%,14rem)] border-t" : "flex-1"} @[544px]/files:h-auto @[544px]/files:w-[42%] @[544px]/files:max-w-[420px] @[544px]/files:flex-none @[544px]/files:border-t-0 @[544px]/files:border-l`}>
      <div className="flex shrink-0 gap-2 p-2 @[544px]/files:flex-col @[544px]/files:gap-3 @[544px]/files:p-3">
        <select
          aria-label={panelsCopy("tabFileScope")}
          value={scope}
          onChange={(e) => onScope(e.target.value === "conversation" ? "conversation" : "workspace")}
          className="h-8 min-w-0 max-w-[56%] shrink-0 rounded-lg border border-[var(--border)] bg-[var(--field-bg)] px-2 text-[13px] @[544px]/files:max-w-none @[544px]/files:text-sm"
        >
          <option value="workspace">{panelsCopy("tabWholeWorkspace")}</option>
          <option value="conversation">{isRun ? panelsCopy("tabThisRun") : panelsCopy("tabThisConversation")}</option>
        </select>
        <label className="flex h-8 min-w-0 grow items-center gap-2 rounded-lg border border-[var(--border)] px-2 focus-within:border-[var(--accent)] @[544px]/files:h-10 @[544px]/files:rounded-xl @[544px]/files:px-3">
          <SearchIcon className="hidden h-4 w-4 shrink-0 text-[var(--muted)] @[320px]/files:block" />
          <input
            ref={input}
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
            onKeyDown={(e) => e.key === "Escape" && setFilter("")}
            placeholder={panelsCopy("tabFilterFiles")}
            aria-label={panelsCopy("tabFilterFilesLabel")}
            className="min-w-0 flex-1 bg-transparent text-sm outline-none placeholder:text-[var(--muted)] @[544px]/files:text-[15px]"
          />
        </label>
      </div>
      <div className="min-h-9 flex-1 overflow-y-auto">
        {scope === "conversation" ? (
          <ConversationFiles isRun={isRun} threadId={props.threadId} roots={props.roots} refreshKey={props.refreshKey} selected={props.selected} onOpen={props.onOpen} filter={filter} />
        ) : <FileTree {...props} filter={filter} />}
      </div>
    </div>
  );
}

const fileTabButton =
  "flex size-6 items-center justify-center rounded-md text-[var(--muted)] hover:bg-[var(--card-bg)] hover:text-[var(--fg)]";

function FileTab(props: {
  file: FileRef;
  index: number;
  menu: ReturnType<typeof useFileTabs>["menu"];
  selected: boolean;
  kept: boolean;
  onSelect: () => void;
  onKeep: () => void;
  onClose: () => void;
}) {
  const { file, index, menu, selected, kept, onSelect, onKeep, onClose } = props;
  const name = baseName(file.path);
  const ref = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    const tab = ref.current;
    if (!selected || !tab?.parentElement) return;
    const reveal = () => tab.scrollIntoView({ block: "nearest", inline: "nearest" });
    const observer = new ResizeObserver(reveal);
    observer.observe(tab.parentElement);
    reveal();
    return () => observer.disconnect();
  }, [selected, index]);
  const navigate = (event: KeyboardEvent<HTMLDivElement>) => {
    if (event.target !== event.currentTarget) return;
    const row = event.currentTarget.parentElement;
    if (!row) return;
    const files = Array.from(row.querySelectorAll<HTMLElement>('[role="tab"]'));
    const index = files.indexOf(event.currentTarget);
    const next = { ArrowLeft: index - 1, ArrowRight: index + 1, Home: 0, End: files.length - 1, Enter: index, " ": index }[event.key];
    if (next === undefined) return;
    event.preventDefault();
    const target = files[(next + files.length) % files.length];
    target.focus();
    target.click();
  };
  return (
    <div
      {...menu.trigger(refKey(file))}
      ref={ref}
      role="tab"
      aria-label={name}
      aria-selected={selected}
      tabIndex={selected ? 0 : -1}
      title={file.path}
      className={`flex h-[34px] min-w-0 max-w-full shrink-0 cursor-default items-center gap-2 rounded-[9px] border pl-2.5 pr-1 text-sm leading-5 focus-visible:-outline-offset-2 ${selected
        ? "border-[var(--border)] bg-[var(--field-bg)] text-[var(--fg)] shadow-[var(--tab-shadow)]"
        : "border-transparent text-[var(--muted)] hover:bg-[var(--card-bg)] hover:text-[var(--fg)] data-[menu-open]:bg-[var(--card-bg)]"}`}
      onKeyDown={navigate}
      onClick={onSelect}
      onDoubleClick={onKeep}
    >
      <FileIcon aria-hidden="true" strokeWidth={1.75} className="hidden size-4 shrink-0 @[22rem]/files:block" />
      <span className={`min-w-0 max-w-[180px] truncate ${kept ? "" : "italic"}`}>{name}</span>
      <span className="flex shrink-0">
        {selected && (
          <button type="button" title={kept ? panelsCopy("tabLetTheNextFileReplaceThisTab") : panelsCopy("tabKeepThisTabOpen")} aria-pressed={kept} className={fileTabButton} onClick={(e) => { e.stopPropagation(); onKeep(); }}>
            <PinIcon className={`size-3.5 ${kept ? "fill-current" : ""}`} />
          </button>
        )}
        <button type="button" title={panelsCopy("close")} className={fileTabButton} onClick={(e) => { e.stopPropagation(); onClose(); }}>
          <CloseIcon className="size-3.5" />
        </button>
      </span>
    </div>
  );
}

function Breadcrumb({ roots, file }: { roots: WorkspaceRoot[] | null; file: FileRef | null }) {
  if (!file) return <span className="min-w-0 flex-1" />;
  const folders = file.path.split("/").slice(0, -1);
  const shown = [roots?.[file.root]?.name ?? "Workspace", ...folders];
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

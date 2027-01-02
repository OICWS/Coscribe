import { useMemo, useRef, useState, useLayoutEffect } from "react";
import { sk } from "../../../lib/skillsCopy";
import type { SkillFileContentResult } from "../../../types/plugins";
import { DownloadIcon } from "../../icons";
import { buildFileTree, shortDate, tabClass } from "./helpers";
import { FileTreeView } from "./FileTree";
import { FileViewer } from "./FileViewer";
import { downloadSkill } from "./downloadSkill";

export function FileTabs({ files, onChange, available = true, count }: {
  files: boolean;
  onChange: (files: boolean) => void;
  available?: boolean;
  count?: number;
}) {
  const tabs = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    if (!files || !tabs.current) return;
    const panel = tabs.current.closest("[data-settings-scroll]");
    if (panel) panel.scrollTop = 0;
    tabs.current.querySelector<HTMLButtonElement>('[aria-pressed="true"]')?.focus({ preventScroll: true });
  }, [files]);
  return <div ref={tabs} className="flex flex-wrap border-b border-[var(--border)] @max-[14rem]:[&_button]:px-1.5 @max-[14rem]:[&_button]:text-[13px]">
    <button type="button" className={tabClass(!files)} aria-pressed={!files} onClick={() => onChange(false)}>{sk("overview")}</button>
    {available && <button type="button" className={tabClass(files)} aria-pressed={files} onClick={() => onChange(true)}>
      {sk("contents")}{count !== undefined && <span className="text-[var(--muted)]"> &middot; {count}</span>}
    </button>}
  </div>;
}

interface ContentProps {
  files: string[];
  selected?: string | null;
  onSelect: (path: string) => void;
  source: string;
  load: (path: string) => Promise<SkillFileContentResult>;
  name: string;
  version?: string;
  updated?: string;
  commit?: string;
  download?: { identity: string; plugin: boolean };
}

function FileBar({ name, version, updated, commit, download, source }: ContentProps) {
  const [saving, setSaving] = useState(false);
  const [failed, setFailed] = useState(false);
  async function save() {
    if (!download || saving) return;
    setFailed(false);
    setSaving(true);
    try {
      await downloadSkill(download.identity, download.plugin, source);
    } catch {
      setFailed(true);
    } finally {
      setSaving(false);
    }
  }
  return <div className="grid grid-cols-[minmax(0,1fr)_auto] items-start gap-2">
    <span className="min-w-0 justify-self-start rounded-lg bg-[var(--card-bg)] px-3 py-1.5 @max-[14rem]:px-1.5 text-sm [overflow-wrap:anywhere] @max-[18rem]:text-xs">
      {[name, version].filter(Boolean).join(" ")}
      {updated && <> {sk("updated")} {shortDate(updated)}</>}
      {commit && <span title={commit}> · {commit.slice(0, 8)}</span>}
      {" · "}{sk(download ? "installedCopy" : "catalogCopy")}
    </span>
    {download && <button type="button" onClick={save} disabled={saving} title={sk("export")} aria-label={sk("export")}
      className="ml-auto shrink-0 rounded-lg p-2 hover:bg-[var(--card-bg)] disabled:opacity-50">
      <DownloadIcon className="size-5" />
    </button>}
    {failed && <span role="alert" className="col-span-2 text-sm text-[var(--danger)] [overflow-wrap:anywhere]">{sk("exportError")}</span>}
  </div>;
}

export function ContentBrowser(props: ContentProps) {
  const { files, selected, onSelect, source, load } = props;
  const [folders, setFolders] = useState(new Map<string, boolean>());
  const tree = useMemo(() => buildFileTree(files), [files]);
  const path = selected ?? files.find((f) => f.toLowerCase() === "readme.md")
    ?? files.find((f) => f === "SKILL.md" || f.endsWith("/SKILL.md")) ?? files[0];
  const directory = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    const panel = directory.current;
    const item = panel?.querySelector<HTMLElement>('[aria-current="true"]');
    if (panel && item) {
      const top = item.getBoundingClientRect().top - panel.getBoundingClientRect().top;
      if (top < 0 || top + item.offsetHeight > panel.clientHeight) panel.scrollTop += top - panel.clientHeight / 2;
    }
  }, [path]);
  if (!path) return <p className="text-sm text-[var(--muted)]">{sk("noFiles")}</p>;
  return (
    <div className="flex min-w-0 flex-col gap-4">
      <FileBar {...props} />
      <div className="flex h-[clamp(24rem,calc(100dvh-26rem),52rem)] flex-col overflow-hidden rounded-xl border border-[var(--border)] @xl:flex-row">
        <div ref={directory} className="max-h-36 shrink-0 @max-[18rem]:max-h-28 overflow-auto border-b border-[var(--border)] p-2 @xl:max-h-none @xl:w-[clamp(10rem,32%,19rem)] @xl:border-b-0 @xl:border-r">
          <FileTreeView node={tree} prefix="" depth={0} selectedPath={path} folders={folders}
            onToggleDir={(folder, open) => setFolders(new Map(folders).set(folder, open))}
            onSelectFile={onSelect} />
        </div>
        {files.includes(path)
          ? <FileViewer key={JSON.stringify([source, path])} path={path} load={load} />
          : <p role="alert" className="p-4 text-sm text-[var(--muted)]">{sk("missingFile")}</p>}
      </div>
    </div>
  );
}

import { useMemo, useState } from "react";
import { sk } from "../../../lib/skillsCopy";
import type { SkillFileContentResult } from "../../../types/plugins";
import { getSkillFileContent, getSkillFiles } from "../../../lib/pluginRest";
import { useFetchOnActive } from "../../../lib/useFetchOnActive";
import { FetchRetry } from "../FetchRetry";
import { buildFileTree } from "./helpers";
import { FileTreeView } from "./FileTree";
import { FileViewer } from "./FileViewer";

export function PackageContents({ name, sourceId, initial }: { initial?: string; name: string; sourceId: string }) {
  const { data, status, retry, error } = useFetchOnActive(true, () => getSkillFiles(name, sourceId, true), { files: [] });
  const [selection, setSelection] = useState<string | null>(null);
  if (status !== "success") return <FetchRetry status={status} error={error} onRetry={retry} />;
  const selected = selection ?? (initial && data.files.includes(initial) ? initial : data.files.find((path) => path === "README.md")) ?? data.files.find((path) => path.endsWith("SKILL.md")) ?? data.files[0];
  return <ContentBrowser files={data.files} selected={selected} onSelect={setSelection} source={sourceId}
    load={(path) => getSkillFileContent(name, path, sourceId, true)} />;
}

export function ContentBrowser({ files, selected, onSelect, source, load }: {
  files: string[];
  selected?: string | null;
  onSelect: (path: string) => void;
  source: string;
  load: (path: string) => Promise<SkillFileContentResult>;
}) {
  const [collapsed, setCollapsed] = useState<Set<string>>(new Set());
  const tree = useMemo(() => buildFileTree(files), [files]);
  if (!selected) return <p className="text-sm text-[var(--muted)]">{sk("noFiles")}</p>;
  return (
    <div className="flex h-[min(62vh,520px)] min-h-96 flex-col overflow-hidden rounded-xl border border-[var(--border)] @xl:flex-row">
      <div className="max-h-36 shrink-0 overflow-y-auto border-b border-[var(--border)] bg-[var(--card-bg)]/40 p-2 @xl:max-h-none @xl:w-52 @xl:border-b-0 @xl:border-r">
        <FileTreeView node={tree} prefix="" depth={0} selectedPath={selected} collapsed={collapsed}
          onToggleDir={(path) => {
            const next = new Set(collapsed);
            if (next.has(path)) next.delete(path);
            else next.add(path);
            setCollapsed(next);
          }}
          onSelectFile={onSelect} />
      </div>
      <FileViewer source={source} path={selected} load={load} />
    </div>
  );
}

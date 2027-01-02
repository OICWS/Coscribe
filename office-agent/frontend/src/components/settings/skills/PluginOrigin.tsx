import type { ReactNode } from "react";
import { sk } from "../../../lib/skillsCopy";
import type { InstalledPluginInfo, SkillPlugin } from "../../../types/plugins";
import { Requirements } from "./PluginHeader";
import { originLabel, shortDate } from "./helpers";

function githubPath(path: string) {
  return path.split("/").map(encodeURIComponent).join("/");
}

const link = "text-[var(--accent)] underline underline-offset-2";

export function PluginStatus({ plugin, onRetry }: { plugin: SkillPlugin; onRetry: () => void }) {
  const { status, source_path: folder } = plugin;
  if (!status) return null;
  const retry = folder !== undefined && ["pin_failed", "unreadable", "unverified", "missing_folder"].includes(status);
  return (
    <div role="status" className="flex flex-wrap items-center justify-between gap-2 rounded-lg bg-[var(--card-bg)] p-3 text-sm">
      <span>{sk(`unsupported_${status}`)}</span>
      {retry && <button type="button" className={link} onClick={onRetry}>{sk("retry")}</button>}
    </div>
  );
}

function Fact({ label, children }: { label: string; children: ReactNode }) {
  return <div className="space-y-1">
    <dt className="text-sm text-[var(--muted)]">{label}</dt>
    <dd>{children}</dd>
  </div>;
}

export function PluginOverview({ plugin, access, children }: {
  plugin: SkillPlugin | InstalledPluginInfo;
  access: ReactNode;
  children: ReactNode;
}) {
  const catalog = "id" in plugin ? plugin : undefined;
  const repo = "id" in plugin ? plugin.repo : plugin.source_repo ?? originLabel(plugin);
  const { source_path: folder, license_file: file, commit } = catalog ?? {};
  const { author, version, updated, license, description } = plugin;
  const base = `https://github.com/${repo}`;
  return (
    <div className="grid grid-cols-1 gap-y-7 text-[15px] leading-relaxed [overflow-wrap:anywhere] @2xl:grid-cols-[minmax(0,2.25fr)_minmax(12rem,1fr)] @2xl:gap-x-[4%]">
      <div className="flex min-w-0 flex-col gap-7">
        {description && <p>{description}</p>}
        {children}
      </div>
      <aside className="min-w-0 space-y-5">
        <dl className="flex flex-col gap-5">
          {author && <Fact label={sk("developer")}>{author}</Fact>}
          {access && <Fact label={sk("accessLabel")}>{access}</Fact>}
          {repo && <Fact label={sk("packageSource")}>
            {catalog && commit ? <a className={link} href={`${base}/tree/${commit}${folder ? "/" + githubPath(folder) : ""}`} target="_blank" rel="noreferrer">
              {repo}{folder && ` / ${folder}`}
            </a> : repo}
          </Fact>}
          {(version || updated) && <Fact label={sk(version ? "versionLabel" : "lastChanged")}>
            {version}{updated && <span className="text-[var(--muted)]">{version && " · "}{shortDate(updated)}</span>}
          </Fact>}
          {(license || file || (catalog?.source && !catalog.status)) && <Fact label={sk("packageLicense")}>
            {license || sk("unknownLicense")}
            {file && commit && <a className={`ml-2 ${link}`} href={`${base}/blob/${commit}/${githubPath(file)}`} target="_blank" rel="noreferrer">{file}</a>}
          </Fact>}
          {commit && <Fact label={sk("packageCommit")}><span className="select-text font-mono text-[13px]">{commit}</span></Fact>}
        </dl>
        <Requirements items={plugin.requirements} />
      </aside>
    </div>
  );
}

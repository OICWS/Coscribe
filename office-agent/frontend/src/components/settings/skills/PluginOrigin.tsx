import { sk } from "../../../lib/skillsCopy";
import type { SkillPlugin } from "../../../types/plugins";

function githubPath(path: string) {
  return path.split("/").map(encodeURIComponent).join("/");
}

export function PluginOrigin({ plugin, onRetry }: { plugin: SkillPlugin; onRetry: () => void }) {
  const { repo, commit, status, source_path: folder, license_file: file } = plugin;
  const retry = folder !== undefined && status && ["pin_failed", "unreadable", "unverified", "missing_folder"].includes(status);
  const base = `https://github.com/${repo}`;
  const link = "text-[var(--accent)] underline-offset-2 hover:underline";
  return (
    <div className="flex flex-col gap-3 text-sm [overflow-wrap:anywhere]">
      {status && (
        <div role="status" className="flex flex-wrap items-center justify-between gap-2 rounded-lg bg-[var(--card-bg)] p-3">
          <span>{sk(`unsupported_${status}`)}</span>
          {retry && <button type="button" className={link} onClick={onRetry}>{sk("retry")}</button>}
        </div>
      )}
      {folder !== undefined && (
        <dl className="grid grid-cols-1 gap-x-5 gap-y-1 rounded-xl border border-[var(--border)] px-4 py-3 @sm:grid-cols-[auto_minmax(0,1fr)] @sm:gap-y-2">
          <dt className="text-[var(--muted)]">{sk("packageRepository")}</dt>
          <dd>
            {commit ? <a className={link} href={`${base}/tree/${commit}/${githubPath(folder)}`} target="_blank" rel="noreferrer">
              {repo}{folder && ` / ${folder}`}
            </a> : repo}
          </dd>
          {commit && <>
            <dt className="text-[var(--muted)]">{sk("packageCommit")}</dt>
            <dd className="select-text font-mono text-[13px]">{commit}</dd>
          </>}
          {plugin.revision && <>
            <dt className="text-[var(--muted)]">{sk("packageLicense")}</dt>
            <dd className="flex flex-wrap items-baseline gap-x-3">
              {plugin.license || sk("unknownLicense")}
              {file && <a className={link} href={`${base}/blob/${commit}/${githubPath(file)}`} target="_blank" rel="noreferrer">{file}</a>}
            </dd>
          </>}
        </dl>
      )}
      {plugin.revision && !status && <p className="text-[var(--muted)]">{sk("externalNotice")}</p>}
    </div>
  );
}

import { sk } from "../../../lib/skillsCopy";
import { useCallback, useEffect, useState } from "react";
import { addSkillPlugin, getSkillPlugin, getSkillPluginFile, resolveSkillPlugin } from "../../../lib/pluginRest";
import type { SkillPluginDetail } from "../../../types/plugins";
import { primaryButtonClass } from "../SettingRow";
import { CheckIcon } from "../../icons";
import { ListSkeleton } from "../../Skeleton";
import { PluginHeader } from "./PluginHeader";
import { PluginOverview, PluginStatus } from "./PluginOrigin";
import { ComponentGroups } from "./ComponentGroups";
import { hasConnector, isInstalled } from "./helpers";
import { SkillBadge } from "./badges";
import { ContentBrowser, FileTabs } from "./PackageContents";

async function openPlugin(id: string, retry: boolean, signal: AbortSignal, onResolved?: () => void) {
  if (!retry) {
    const detail = await getSkillPlugin(id);
    signal.throwIfAborted();
    if (detail.status !== "pending") return detail;
  }
  // Persisting a pin needs a launch token. A GET must remain read-only.
  const resolved = await resolveSkillPlugin(id);
  if ("error" in resolved) throw new Error(resolved.error);
  onResolved?.();
  return resolved;
}

// Older catalogs omitted paths. A name alone must never pick between two folders.
function legacyPath(plugin: SkillPluginDetail, name: string) {
  if (plugin.skill_details.filter((s) => s.name === name).length !== 1) return;
  const suffix = `${name}/SKILL.md`;
  const matches = plugin.files.filter((file) =>
    file === suffix || file.endsWith("/" + suffix) || (file === "SKILL.md" && plugin.skills.length === 1));
  return matches.length === 1 ? matches[0] : undefined;
}

function accessNote(plugin: SkillPluginDetail) {
  if (plugin.status) return null;
  if (plugin.revision) return sk("externalNotice");
  if (plugin.source) return sk("userSource", { name: plugin.repo });
  const detail = plugin.license === "Apache-2.0" ? "Apache License 2.0" : plugin.license;
  return sk("catalogSource", { name: plugin.repo, detail, count: plugin.skills.length });
}

export function PluginDetailView({
  id,
  backLabel = sk("discover"),
  onBack,
  onAdded,
  onResolved,
}: {
  id: string;
  backLabel?: string;
  onBack: () => void;
  onAdded: () => void;
  onResolved?: () => void;
}) {
  const [plugin, setPlugin] = useState<SkillPluginDetail | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [files, setFiles] = useState(false);
  const [selected, setSelected] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  const [addError, setAddError] = useState<string | null>(null);
  const pin = plugin?.source ? plugin.revision ?? plugin.commit : undefined;

  const load = useCallback((retry = false) => {
    const controller = new AbortController();
    openPlugin(id, retry, controller.signal, onResolved)
      .then((detail) => {
        if (controller.signal.aborted) return;
        setPlugin(detail);
        if (!detail.files.length) setFiles(false);
      })
      .catch((err: unknown) => {
        if (!controller.signal.aborted) setLoadError(err instanceof Error ? err.message : sk("packageError"));
      });
    return () => controller.abort();
  }, [id, onResolved]);
  useEffect(() => load(), [load]);

  const add = async () => {
    setAdding(true);
    setAddError(null);
    // A user-added source can change in another window. Curated entries
    // are pinned by the bundled catalog and keep their original endpoint.
    const result = await addSkillPlugin(id, pin);
    setAdding(false);
    if ("error" in result) {
      setAddError(result.error);
      if (plugin?.revision) setFiles(false);
    }
    load();
    onAdded();
  };

  if (!plugin) {
    return (
      <div className="flex flex-col gap-5">
        <button type="button" className="w-fit text-sm" onClick={onBack}>{backLabel}</button>
        {loadError ? <p role="alert" className="text-sm text-[var(--danger)]">{loadError}</p> : <ListSkeleton label={sk("loading")} />}
      </div>
    );
  }
  const complete = isInstalled(plugin);
  const source = [sk(plugin.source ? "origin_custom" : "origin_official"), plugin.source ?? plugin.repo].filter(Boolean).join(" · ");
  const parts = [...(plugin.components ?? []).filter((item) => item.kind !== "skill"),
    ...plugin.skill_details.map((item) => ({ ...item, kind: "skill" as const, path: item.path ?? legacyPath(plugin, item.name) }))];
  return (
    <div className="@container flex min-w-0 flex-col gap-6 max-sm:gap-4">
      <PluginHeader name={plugin.title} onBack={onBack} backLabel={backLabel} source={source} icon={<SkillBadge large />}>
        {plugin.status || (!plugin.skills.length && !hasConnector(plugin)) ? <span className="text-sm text-[var(--muted)]">{sk("notSupported")}</span> : complete ? (
          <span className="flex shrink-0 items-center gap-1 px-3 text-sm text-[var(--muted)]">
            <CheckIcon className="h-4 w-4" /> {sk("added")}
          </span>
        ) : (
          <button
            type="button"
            disabled={adding}
            className={primaryButtonClass}
            onClick={add}
          >
            {adding ? sk("adding") : plugin.added > 0 ? sk("addRest") : sk("install")}
          </button>
        )}
      </PluginHeader>
      {plugin.update_available && <p role="status" className="rounded-lg bg-[var(--card-bg)] p-3 text-sm">{sk("updateHint")}</p>}
      {addError && (
        <p role="alert" className="text-sm text-[var(--danger)]">
          {addError}
        </p>
      )}
      <PluginStatus plugin={plugin} onRetry={() => { setPlugin(null); setLoadError(null); load(true); }} />
      <FileTabs files={files} onChange={setFiles} available={!!plugin.files.length} count={plugin.files.length} />
      <div hidden={files}>
        <PluginOverview plugin={plugin} access={accessNote(plugin)}>
          <ComponentGroups items={parts} paths={plugin.files} onFile={(path) => { setSelected(path); setFiles(true); }} />
        </PluginOverview>
      </div>
      {files && <ContentBrowser key={pin ?? plugin.commit} files={plugin.files} source={plugin.id} selected={selected} onSelect={setSelected}
        name={plugin.title} version={plugin.version} updated={plugin.updated} commit={plugin.commit}
        load={(path) => getSkillPluginFile(plugin.id, path, pin)} />}
    </div>
  );
}

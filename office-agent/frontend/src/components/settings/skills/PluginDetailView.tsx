import { sk } from "../../../lib/skillsCopy";
import { useCallback, useEffect, useState } from "react";
import { addSkillPlugin, getSkillPlugin, getSkillPluginFile, resolveSkillPlugin } from "../../../lib/pluginRest";
import type { SkillPluginDetail } from "../../../types/plugins";
import { primaryButtonClass } from "../SettingRow";
import { CheckIcon } from "../../icons";
import { ListSkeleton } from "../../Skeleton";
import { PluginHeader, Requirements } from "./PluginHeader";
import { PluginOrigin } from "./PluginOrigin";
import { ComponentGroups } from "./ComponentGroups";
import { hasConnector, isInstalled, shortDate, tabClass } from "./helpers";
import { SkillBadge } from "./badges";
import { ContentBrowser } from "./PackageContents";
import type { PluginTab } from "./types";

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
  const [tab, setTab] = useState<PluginTab>("overview");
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
        setSelected((prev) => prev && detail.files.includes(prev)
          ? prev : (detail.files.find((f) => f.endsWith("/SKILL.md")) ?? detail.files[0] ?? null));
      })
      .catch((err: unknown) => {
        if (!controller.signal.aborted) setLoadError(err instanceof Error ? err.message : sk("packageError"));
      });
    return () => controller.abort();
  }, [id, onResolved]);
  useEffect(() => load(), [load]);

  const tabButton = (value: PluginTab, label: string, count?: number) => (
    <button type="button" aria-pressed={tab === value} className={tabClass(tab === value)} onClick={() => setTab(value)}>
      {label}
      {count !== undefined && <span className="text-[var(--muted)]"> &middot; {count}</span>}
    </button>
  );

  const add = async () => {
    setAdding(true);
    setAddError(null);
    // A user-added source can change in another window. Curated entries
    // are pinned by the bundled catalog and keep their original endpoint.
    const result = await addSkillPlugin(id, pin);
    setAdding(false);
    if ("error" in result) {
      setAddError(result.error);
      if (plugin?.revision) setTab("overview");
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
  const source = [sk(plugin.source ? "origin_custom" : "origin_official"), plugin.author, plugin.source ?? plugin.repo,
    plugin.revision && plugin.version && sk("version", { name: plugin.version }),
    plugin.updated && shortDate(plugin.updated)].filter(Boolean).join(" · ");
  return (
    <div className="@container flex h-full min-h-0 flex-col gap-5">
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
      <div className="flex flex-wrap border-b border-[var(--border)]">
        {tabButton("overview", sk("overview"))}
        {plugin.files.length > 0 && tabButton("contents", sk("contents"), plugin.files.length)}
        {plugin.skills.length > 0 && tabButton("skills", sk("skills"), plugin.skills.length)}
      </div>

      {tab === "overview" && (
        <div className="flex flex-col gap-4">
          {(plugin.status || plugin.revision) && <PluginOrigin plugin={plugin} onRetry={() => { setPlugin(null); setLoadError(null); load(true); }} />}
          <p className="text-[15px] leading-relaxed [overflow-wrap:anywhere]">{plugin.description}</p>
          <ComponentGroups items={[...(plugin.components ?? []).filter((item) => item.kind !== "skill"),
            ...plugin.skill_details.map((s) => ({ ...s, kind: "skill" as const }))]}
            onFile={(path) => { setSelected(path); setTab("contents"); }} />
          <Requirements items={plugin.requirements} />
          {!plugin.status && !plugin.revision && <PluginCredits plugin={plugin} />}
        </div>
      )}

      {tab === "contents" && (
        <ContentBrowser key={pin ?? plugin.commit} files={plugin.files} source={plugin.id} selected={selected} onSelect={setSelected}
          load={(path) => getSkillPluginFile(plugin.id, path, pin)} />
      )}

      {tab === "skills" && (
        <div>
          {plugin.skill_details.map((skill) => (
            <button
              key={skill.name}
              type="button"
              className="flex w-full flex-col gap-0.5 border-b border-[var(--border)] py-3.5 text-left last:border-b-0 hover:opacity-80"
              onClick={() => {
                setSelected(skill.path && plugin.files.includes(skill.path)
                  ? skill.path
                  : plugin.files.find((f) => f === `${skill.name}/SKILL.md` || f.endsWith(`/${skill.name}/SKILL.md`)) ?? null);
                setTab("contents");
              }}
            >
              <span className="text-[15px]">{skill.name}</span>
              <span className="line-clamp-2 text-sm text-[var(--muted)]">{skill.description}</span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

function PluginCredits({ plugin }: { plugin: SkillPluginDetail }) {
  return (
    <>
      {plugin.source && !plugin.license && <p className="text-sm text-[var(--muted)]">{sk("unknownLicense")}</p>}
      <p className="break-all text-sm text-[var(--muted)]">
        {[plugin.version && sk("version", { name: plugin.version }), plugin.license && sk("licenseName", { name: plugin.license }), plugin.commit].filter(Boolean).join(" · ")}
      </p>
      <p className="text-sm text-[var(--muted)]">
        {plugin.source
          ? sk("userSource", { name: plugin.repo })
          : sk("catalogSource", { name: plugin.repo, detail: plugin.license === "Apache-2.0" ? "Apache License 2.0" : plugin.license, count: plugin.skills.length })}
      </p>
    </>
  );
}

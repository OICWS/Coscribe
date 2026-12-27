import { sk } from "../../../lib/skillsCopy";
import { useEffect, useState, type ReactNode } from "react";
import { getPluginSources, getSkillPlugins, removePluginSource, type PluginSourceRow } from "../../../lib/pluginRest";
import type { SkillPlugin } from "../../../types/plugins";
import { ListSkeleton } from "../../Skeleton";
import { hasConnector, matches, type PluginFilter } from "./helpers";
import { AddSourceForm } from "./AddSourceForm";
import { PluginCard } from "./PluginCard";

/** Discover: Coscribe's own catalog, then the plugins of each source the person added. */
export function DiscoverPane({ search, filter, onOpen }: { filter: PluginFilter; search: string; onOpen: (id: string) => void }) {
  const [catalog, setCatalog] = useState<SkillPlugin[] | null>(null);
  const [sources, setSources] = useState<PluginSourceRow[]>([]);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [removeError, setRemoveError] = useState<string | null>(null);

  const load = () => {
    Promise.all([getSkillPlugins(), getPluginSources()])
      .then(([plugins, rows]) => {
        setLoadError(null);
        setCatalog(plugins);
        setSources(rows);
      })
      .catch((err: unknown) => setLoadError(err instanceof Error ? err.message : sk("loadDiscover")));
  };
  useEffect(load, []);

  const removeSource = async (repo: string) => {
    const result = await removePluginSource(repo);
    setRemoveError("error" in result ? result.error : null);
    load();
  };

  if (loadError) {
    return (
      <p className="text-sm text-[var(--danger)]">
        {sk("loadError")} {loadError} --{" "}
        <button type="button" className="underline" onClick={load}>
          {sk("retry")}
        </button>
      </p>
    );
  }
  if (catalog === null) return <ListSkeleton label={sk("loading")} />;

  const visible = catalog.filter((e) => (filter === "all" || (filter === "connectors" ? hasConnector(e) : e.skills.length > 0)) &&
    matches(search, e.title, e.description, e.repo, e.author, ...e.skills, ...(e.components ?? []).map((c) => c.name)));
  const curated = visible.filter((p) => p.source === null);
  const grid = (plugins: SkillPlugin[]) =>
    plugins.length === 0 ? (
      <p className="py-3 text-sm text-[var(--muted)]">{search.trim() ? sk("noPackages", { name: search.trim() }) : sk("emptySource")}</p>
    ) : (
      <div className="grid grid-cols-1 gap-3 @xl:grid-cols-2">
        {plugins.map((plugin) => (
          <PluginCard key={plugin.id} plugin={plugin} onOpen={() => onOpen(plugin.id)} />
        ))}
      </div>
    );

  return (
    <div className="flex flex-col gap-6">
      {(curated.length > 0 || filter !== "connectors") && <section className="flex flex-col gap-2">
        <h3 className="text-[17px] font-medium">{sk("catalog")}</h3>
        {grid(curated)}
        <p className="text-xs text-[var(--muted)]">
          {sk("license")}
        </p>
      </section>}
      {removeError && (
        <p role="alert" className="text-sm text-[var(--danger)]">
          {removeError}
        </p>
      )}
      {sources.filter((source) => filter !== "connectors" || visible.some((p) => p.source === source.repo)).map((source) => (
        <SourceSection key={source.repo} source={source} onRemove={() => removeSource(source.repo)}>
          {grid(visible.filter((p) => p.source === source.repo))}
        </SourceSection>
      ))}
      {filter !== "connectors" && <AddSourceForm onAdded={load} />}
    </div>
  );
}

function SourceSection({ source, onRemove, children }: { source: PluginSourceRow; onRemove: () => void; children: ReactNode }) {
  return (
    <section className="flex flex-col gap-2">
      <div className="flex items-center gap-2">
        <h3 className="min-w-0 flex-1 truncate text-[15px] font-medium">github.com/{source.repo}</h3>
        <button type="button" className="shrink-0 text-sm text-[var(--muted)] hover:text-[var(--fg)]" onClick={onRemove}>
          {sk("removeSource")}
        </button>
      </div>
      <p className="text-xs text-[var(--muted)]">
        {sk("warning")}
        {!source.unsupported?.length && source.elsewhere > 0 && sk("elsewhere", { count: source.elsewhere })}
      </p>
      {source.unsupported?.map((item, index) => (
        <div key={index} className="rounded-lg bg-[var(--card-bg)] p-3 text-sm">
          <p className="font-medium">{item.name}</p>
          <p className="text-[var(--muted)]">{sk(`unsupported_${item.reason}`)} {item.requirements.join(", ")}</p>
        </div>
      ))}
      {children}
    </section>
  );
}

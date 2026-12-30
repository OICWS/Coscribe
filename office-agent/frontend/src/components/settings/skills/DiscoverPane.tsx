import { ArrowRightIcon } from "../../icons";
import { sk } from "../../../lib/skillsCopy";
import { useEffect, useState, type ReactNode } from "react";
import { getPluginSources, getSkillPlugins, removePluginSource, type PluginSourceRow } from "../../../lib/pluginRest";
import type { SkillPlugin } from "../../../types/plugins";
import { ListSkeleton } from "../../Skeleton";
import { hasConnector, matches, type PluginFilter } from "./helpers";
import type { PluginScope } from "./PluginFilterMenu";
import { PluginCard } from "./PluginCard";

/** Discover: Coscribe's own catalog, then the plugins of each source the person added. */
export function DiscoverPane({ search, filter, scope, onOpen, connectors, sorted }: {
  scope: PluginScope | null;
  sorted: boolean; connectors: { title: string; element: ReactNode }[]; filter: PluginFilter; search: string; onOpen: (id: string) => void }) {
  const [showAll, setShowAll] = useState(false);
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
    matches(search, e.title, e.description, e.source ?? "", e.repo, e.author, ...e.skills, ...(e.components ?? []).map((c) => c.name)));
  // Only the bundled directory has checked service addresses and publisher repositories.
  // A user-added marketplace can list an identical repository, name and version.
  const curated = visible.filter((p) => p.source === null && (scope !== "verified" || (p.repo && p.commit && !p.status)));
  const external = sources.filter((source) => (!scope && filter !== "connectors") ||
    visible.some((p) => p.source === source.repo));
  const cards = (plugins: SkillPlugin[]) => plugins.map((plugin) => ({
    title: plugin.title, element: <PluginCard key={plugin.id} plugin={plugin} onOpen={() => onOpen(plugin.id)} />,
  }));
  const packages = cards(curated);
  const popular = [...connectors.slice(0, 6), ...packages.slice(0, 6), ...connectors.slice(6), ...packages.slice(6)];
  if (sorted) {
    popular.sort((a, b) => a.title.localeCompare(b.title));
    visible.sort((a, b) => a.title.localeCompare(b.title));
  }
  const grid = (plugins: typeof popular) =>
    plugins.length === 0 ? (
      <p className="py-3 text-sm text-[var(--muted)]">{search.trim() ? sk("noPackages", { name: search.trim() }) : sk("emptySource")}</p>
    ) : (
      <div className="grid grid-cols-1 gap-x-8 @xl:grid-cols-2">
        {plugins.map((card) => card.element)}
      </div>
    );

  return (
    <div className="flex flex-col gap-6">
      {scope !== "community" && <section className="mt-4 flex flex-col gap-2">
        <header className="flex justify-between text-[15px]">
          <h3 className="font-semibold">{sk("popular")}</h3>
          {popular.length > 12 && <button type="button" className="flex items-center gap-1 hover:underline"
            aria-expanded={showAll} onClick={() => setShowAll(!showAll)}>
            {sk(showAll ? "showLess" : "showAll")} <ArrowRightIcon className="h-4 w-4" />
          </button>}
        </header>
        {grid(showAll || search.trim() ? popular : popular.slice(0, 12))}
        <p className="text-xs text-[var(--muted)]">
          {sk("license")}
        </p>
      </section>}
      {scope === "community" && !external.length && <p role="status" className="text-sm text-[var(--muted)]">
        {search.trim() ? sk("noPackages", { name: search.trim() }) : sk("noCommunity")}
      </p>}
      {removeError && (
        <p role="alert" className="text-sm text-[var(--danger)]">
          {removeError}
        </p>
      )}
      {scope !== "verified" && external.map((source) => (
        <SourceSection key={source.repo} source={source} onRemove={() => removeSource(source.repo)}>
          {grid(cards(visible.filter((p) => p.source === source.repo)))}
        </SourceSection>
      ))}
    </div>
  );
}

function SourceSection({ source, onRemove, children }: { source: PluginSourceRow; onRemove: () => void; children: ReactNode }) {
  return (
    <section className="flex flex-col gap-2">
      <div className="flex items-center gap-2">
        <h3 className="min-w-0 truncate text-[15px] font-medium">github.com/{source.repo}</h3>
        <span className="mr-auto rounded-full bg-[var(--card-bg)] px-2 text-xs text-[var(--muted)]">{source.plugins}</span>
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

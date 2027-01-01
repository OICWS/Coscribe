import { useState, type ReactNode } from "react";
import { sk } from "../../../lib/skillsCopy";
import { removePluginSource, type PluginSourceRow } from "../../../lib/pluginRest";
import type { SkillPlugin } from "../../../types/plugins";
import { ListSkeleton } from "../../Skeleton";
import { ArrowLeftIcon, ArrowRightIcon } from "../../icons";
import { secondaryButtonClass } from "../SettingRow";
import { hasConnector, matches } from "./helpers";
import { PluginCard } from "./PluginCard";
import type { Marketplace, PluginPages } from "./usePluginPages";

type Card = { title: string; element: ReactNode };

function CatalogStatus({ data }: { data: Marketplace["catalog"] | Marketplace["sources"] }) {
  if (data.status === "error") return <p role="alert" className="text-sm text-[var(--danger)]">
    {sk("loadError")} {data.error} <button type="button" className="underline" onClick={data.retry}>{sk("retry")}</button>
  </p>;
  return data.status !== "success" ? <ListSkeleton label={sk("loading")} /> : null;
}

export function DiscoverPane({ navigation, marketplace, onOpen, connectors }: {
  navigation: PluginPages;
  marketplace: Marketplace;
  connectors: Card[];
  onOpen: (id: string) => void;
}) {
  const { filter, search, scope, sorted, page, showAll } = navigation;
  const { catalog, sources } = marketplace;
  const full = page === "popular";
  if (catalog.status !== "success") return <CatalogStatus data={catalog} />;
  const visible = catalog.data.filter((e) => (filter === "all" || (filter === "connectors" ? hasConnector(e) : e.skills.length > 0)) &&
    matches(search, e.title, e.description, e.source ?? "", e.repo, e.author, ...e.skills, ...(e.components ?? []).map((c) => c.name)));
  // Only the bundled directory has checked service addresses and publisher repositories.
  // A user-added marketplace can list an identical repository, name and version.
  const curated = visible.filter((p) => p.source === null && (scope !== "verified" || (p.repo && p.commit && !p.status)));
  const external = sources.data.filter((source) => (!scope && filter !== "connectors" && !search.trim()) ||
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
  const grid = (items: Card[]) => items.length === 0 ? (
    <p className="py-3 text-sm text-[var(--muted)]">{search.trim() ? sk("noPackages", { name: search.trim() }) : sk("emptySource")}</p>
  ) : (
    <div className="grid grid-cols-1 gap-x-12 @2xl:grid-cols-2">
      {items.map((card) => card.element)}
    </div>
  );

  return (
    <div className="flex flex-col gap-10">
      {scope !== "community" && <section>
        {!full && <header className="mb-1 flex items-center justify-between gap-2">
          <h3 className="text-[17px] font-semibold @max-sm:text-base">{sk("popular")}</h3>
          {popular.length > 12 && !search.trim() &&
            <button type="button" data-plugin-key="popular" className="flex shrink-0 items-center gap-1 hover:underline"
              onClick={() => showAll("popular")}>{sk("showAll")} <ArrowRightIcon className="h-4 w-4" /></button>}
        </header>}
        {grid(full || search.trim() ? popular : popular.slice(0, 12))}
        <p className="mt-4 text-xs text-[var(--muted)]">{sk("license")}</p>
      </section>}
      {(!full || scope === "community") && scope !== "verified" && <>
        <CatalogStatus data={sources} />
        {scope === "community" && sources.status === "success" && !external.length && (
          <p role="status" className="text-sm text-[var(--muted)]">
            {search.trim() ? sk("noPackages", { name: search.trim() }) : sk("noCommunity")}
          </p>
        )}
        {sources.status === "success" && external.map((source) => (
          <SourceSection key={source.repo} source={source} onRemoved={marketplace.refresh}>
            {grid(cards(visible.filter((p) => p.source === source.repo)))}
          </SourceSection>
        ))}
      </>}
    </div>
  );
}

export function SourceManager({ marketplace, backLabel, onBack, onAdd }: {
  marketplace: Marketplace; backLabel: string; onBack: () => void; onAdd: () => void;
}) {
  const { sources } = marketplace;
  return <div className="flex flex-col gap-5">
    <button type="button" className="flex w-fit items-center gap-2 text-sm hover:underline" onClick={onBack}>
      <ArrowLeftIcon className="h-4 w-4" /> {backLabel}
    </button>
    <header className="flex flex-wrap items-center justify-between gap-3">
      <h2 className="text-2xl font-semibold">{sk("manageSources")}</h2>
      <button type="button" className={secondaryButtonClass} onClick={onAdd}>{sk("addSource")}</button>
    </header>
    <CatalogStatus data={sources} />
    {sources.status === "success" && <>
      <p className="text-sm text-[var(--muted)]">{sk(sources.data.length ? "keepInstalled" : "noSources")}</p>
      {sources.data.map((source) => <SourceSection key={source.repo} source={source} onRemoved={marketplace.refresh} />)}
    </>}
  </div>;
}

function SourceSection({ source, onRemoved, children }: { source: PluginSourceRow; onRemoved: () => void; children?: ReactNode }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const remove = async () => {
    setBusy(true);
    const result = await removePluginSource(source.repo);
    setBusy(false);
    if ("error" in result) setError(result.error);
    else onRemoved();
  };
  return (
    <section className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="min-w-0 text-[15px] font-medium [overflow-wrap:anywhere]">github.com/{source.repo}</h3>
        <span className="mr-auto rounded-full bg-[var(--card-bg)] px-2 text-xs text-[var(--muted)]">{source.plugins}</span>
        <button type="button" className="shrink-0 text-sm text-[var(--muted)] hover:text-[var(--fg)]" disabled={busy} onClick={remove}>
          {sk("removeSource")}
        </button>
      </div>
      {error && <p role="alert" className="text-sm text-[var(--danger)]">{error}</p>}
      <p className="text-xs text-[var(--muted)]">
        {sk("warning")}
        {!source.unsupported?.length && source.elsewhere > 0 && sk("elsewhere", { count: source.elsewhere })}
      </p>
      {source.unsupported?.map((item, index) => (
        <div key={index} className="rounded-lg bg-[var(--card-bg)] p-3 text-sm [overflow-wrap:anywhere]">
          <p className="font-medium">{item.name}</p>
          <p className="text-[var(--muted)]">{sk(`unsupported_${item.reason}`)} {item.requirements.join(", ")}</p>
        </div>
      ))}
      {children}
    </section>
  );
}

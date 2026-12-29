import { sk } from "../../lib/skillsCopy";
import { useLayoutEffect, useRef, useState } from "react";
import { getBuiltinPlugins, getInstalledPlugins, getSkills, removeSkill, setSkillEnabled } from "../../lib/pluginRest";
import { useFetchOnActive } from "../../lib/useFetchOnActive";
import type { SkillInfo } from "../../types/plugins";
import { ConfirmDialog } from "../ConfirmDialog";
import { ArrowRightIcon, ArrowLeftIcon, FilterIcon, SearchIcon } from "../icons";
import { FetchRetry } from "./FetchRetry";
import { entryKey, entryMatches, inFilter, listEntries, matches, skillKey, type ListEntry, type PluginFilter } from "./skills/helpers";
import { SegmentedControl } from "./SegmentedControl";
import { useConnectors } from "./useConnectors";
import { BuiltinView } from "./skills/BuiltinView";
import { YoursSections } from "./skills/YoursSections";
import { AddSourceForm } from "./skills/AddSourceForm";
import { AddMenu } from "./skills/AddMenu";
import { InstalledPluginView } from "./skills/InstalledPluginView";
import { SkillDetailView } from "./skills/SkillDetailView";
import { DiscoverPane } from "./skills/DiscoverPane";
import { PluginDetailView } from "./skills/PluginDetailView";
import { UploadSkillView } from "./skills/UploadSkillView";
import type { View, Tab } from "./skills/types";

interface PluginsTabProps {
  initialFilter: PluginFilter;
  start: string | null;
  onOpenBrowser: () => void;
  onOpenWorkspaces: () => void;
  /** "Create a skill" in the Add menu -- closes Settings and prefills the
   * composer with "/skill-creator". */
  onCreateSkill: () => void;
}

type PluginEntry = Extract<ListEntry, { kind: "plugin" }>;

function usePlugins(initialFilter: PluginFilter, start: string | null) {
  const { data: skills, status, error, retry } = useFetchOnActive(true, getSkills, []);
  const packages = useFetchOnActive(true, getInstalledPlugins, []);
  const builtins = useFetchOnActive(true, getBuiltinPlugins, []);
  const [filter, setFilter] = useState<PluginFilter>(initialFilter);
  const [view, setView] = useState<View>({ kind: "list" });
  const [tab, setTab] = useState<Tab>(start ? "discover" : "yours");
  const [sorted, setSorted] = useState(false);
  const [search, setSearch] = useState("");
  const entries = listEntries(skills, packages.data);
  const installed = view.kind === "installed"
    ? entries.find((e): e is PluginEntry => e.kind === "plugin" && entryKey(e) === view.key)
    : undefined;
  const connections = useConnectors(start, tab, setTab, search, packages.retry, installed?.info.name);
  const refresh = () => { retry(); packages.retry(); };
  const [actionError, setActionError] = useState<string | null>(null);
  const [removeTarget, setRemoveTarget] = useState<SkillInfo | PluginEntry | null>(null);

  const toggle = async (target: SkillInfo | PluginEntry) => {
    setActionError(null);
    // A plugin switches as one: every skill of it on, or every one off.
    const members = "info" in target ? target.skills : [target];
    for (const member of members) {
      const result = await setSkillEnabled(member.identity ?? member.name, !target.enabled, member.source_id);
      if ("error" in result) { setActionError(result.error); break; }
    }
    retry();
  };

  const confirmRemove = async () => {
    if (!removeTarget) return;
    const target = removeTarget;
    setRemoveTarget(null);
    setActionError(null);
    const result = "info" in target ? await removeSkill(target.info.name, true, target.info.source_id) : await removeSkill(target.identity ?? target.name, false, target.source_id);
    if ("error" in result) setActionError(result.error);
    setView({ kind: "list" });
    refresh();
  };

  const removeDialog = removeTarget && (
    <ConfirmDialog
      title={"info" in removeTarget ? sk("removePackage", { name: removeTarget.info.name }) : sk("removeSkill", { name: removeTarget.name })}
      description={removeDescription(removeTarget)}
      confirmLabel={sk("remove")}
      onCancel={() => setRemoveTarget(null)}
      onConfirm={confirmRemove}
    />
  );

  const back = () => { setView({ kind: "list" }); setActionError(null); };
  const alert = actionError && <p role="alert" className="mb-3 text-sm text-[var(--danger)]">{actionError}</p>;
  return {
    skills, status, error, retry, packages, builtins, filter, setFilter, view, setView, tab, setTab, search, setSearch, sorted, setSorted,
    connections, refresh, setActionError, setRemoveTarget, toggle, removeDialog, back, alert, entries, installed,
  };
}

export function PluginsTab({ initialFilter, start, onCreateSkill, onOpenBrowser, onOpenWorkspaces }: PluginsTabProps) {
  const plugins = usePlugins(initialFilter, start);
  const { skills, builtins, setFilter, view, setView, setTab, setSearch, connections, refresh,
    setActionError, setRemoveTarget, toggle, removeDialog, back, alert, entries, installed } = plugins;
  if (connections.detail) return connections.detail;
  if (view.kind === "source") return (
    <div className="flex flex-col gap-4">
      <button type="button" className="flex w-fit items-center gap-2 text-sm" onClick={back}>
        <ArrowLeftIcon className="h-4 w-4" /> {sk("discover")}
      </button>
      <AddSourceForm onAdded={() => { setFilter("all"); setSearch(""); back(); }} />
    </div>
  );
  if (view.kind === "upload") {
    return <UploadSkillView onBack={back} onUploaded={() => {
      back();
      setTab("yours");
      setFilter("all");
      setSearch("");
      refresh();
    }} />;
  }
  if (view.kind === "plugin") return <PluginDetailView id={view.id} onBack={back} onAdded={refresh} />;

  const builtin = view.kind === "builtin" ? builtins.data.find((item) => item.id === view.id) : null;
  if (builtin) {
    return <BuiltinView item={builtin} onBack={back}
      onOpenBrowser={onOpenBrowser} onOpenWorkspaces={onOpenWorkspaces} />;
  }

  if (installed) {
    return (
      <>
        {alert}
        <InstalledPluginView
          entry={installed} onBack={back} connectors={connections.rows} onConnector={connections.openRow} onCustom={connections.openDraft}
          onOpenSkill={(skill) => setView({ kind: "detail", key: skillKey(skill) })}
          onToggle={() => toggle(installed)} onRemove={() => setRemoveTarget(installed)}
        />
        {connections.dialog}
        {removeDialog}
      </>
    );
  }

  const skill = view.kind === "detail" ? skills.find((s) => skillKey(s) === view.key) : null;
  if (skill) {
    const parent = entries.find((e) => e.kind === "plugin" && e.skills.includes(skill));
    return (
      <>
        {alert}
        <SkillDetailView
          key={skillKey(skill)}
          skill={skill} backLabel={skill.plugin ?? sk("yourSkills")}
          onBack={() => { setActionError(null); setView(parent ? { kind: "installed", key: entryKey(parent) } : { kind: "list" }); }}
          onToggle={() => toggle(skill)} onRemove={() => setRemoveTarget(skill)}
        />
        {removeDialog}
      </>
    );
  }

  return <PluginList plugins={plugins} onCreateSkill={onCreateSkill} />;
}

function PluginList({ plugins, onCreateSkill }: { plugins: ReturnType<typeof usePlugins>; onCreateSkill: () => void }) {
  const { status, error, retry, packages, builtins, filter, setFilter, setView, tab, setTab, search, setSearch, sorted, setSorted,
    connections, setRemoveTarget, toggle, removeDialog, alert, entries } = plugins;
  // A partial row can show a connector-only package as disabled, or omit the
  // connector from a mixed package. Standalone rows can render immediately.
  const packagesReady = status === "success" && packages.status === "success";
  const visible = entries.filter((e) => (e.kind === "skill" || packagesReady) && inFilter(e, filter) && entryMatches(search, e));
  const tools = filter === "skills" ? [] : builtins.data.filter((item) => matches(search, sk(item.id), item.id, sk(item.id, {}, "en"), ...item.tools));
  const connectors = filter === "skills" ? [] : connections.yours;
  const loaded = packagesReady &&
    (filter === "skills" || (builtins.status === "success" && connections.status === "success"));
  const market = tab === "discover";
  const yours = () => { setTab("yours"); setSearch(""); };
  const browse = () => { setTab("discover"); setSearch(""); setFilter("all"); };
  const start = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => { start.current?.scrollIntoView?.({ block: "start" }); }, [market]);
  const placeholder = sk(market ? "marketSearch" : "search");
  return (
    <div ref={start} data-plugin-market={market || undefined} className="@container flex scroll-mt-8 flex-col gap-5">
      {market && <header className="flex items-center gap-2">
        <button type="button" aria-label={sk("yourSkills")} className="rounded-md p-1 hover:bg-[var(--card-bg)]" onClick={yours}>
          <ArrowLeftIcon className="h-4 w-4" />
        </button>
        <h2 className="text-[28px] font-semibold">{sk("title")}</h2>
      </header>}
      <div className="flex flex-wrap items-center gap-2">
        <div className="flex h-9 min-w-0 flex-1 basis-56 items-center gap-2 rounded-lg bg-[var(--card-bg)] px-3 focus-within:ring-1 focus-within:ring-[var(--focus)]">
          <SearchIcon className="h-4 w-4 shrink-0 text-[var(--muted)]" />
          <input type="search" aria-label={placeholder} placeholder={placeholder} value={search} onChange={(e) => setSearch(e.target.value)}
            className="min-w-0 flex-1 bg-transparent text-sm outline-none placeholder:text-[var(--muted)]" />
        </div>
        <SegmentedControl<PluginFilter> value={filter} onChange={setFilter} options={[
          { value: "all", label: sk("all") }, { value: "connectors", label: sk("connectors") }, { value: "skills", label: sk("skills") },
        ]} />
        <button type="button" title={sk("sort")} aria-label={sk("sort")} aria-pressed={sorted} onClick={() => setSorted(!sorted)}
          className="rounded-lg p-2 text-[var(--muted)] hover:bg-[var(--card-bg)] aria-pressed:bg-[var(--card-bg)] aria-pressed:text-[var(--accent)]">
          <FilterIcon className="h-4 w-4" />
        </button>
        {market && <AddMenu onUpload={() => setView({ kind: "upload" })} onCreate={onCreateSkill}
          onSource={() => setView({ kind: "source" })} onCustom={connections.onCustom} />}
      </div>

      {alert}
      {connections.notice}
      <FetchRetry status={status} error={error} onRetry={retry} />
      <FetchRetry status={packages.status} error={packages.error} onRetry={packages.retry} />
      {filter !== "skills" && (
        <>
          <FetchRetry status={builtins.status} error={builtins.error} onRetry={builtins.retry} />
          <FetchRetry status={connections.status} onRetry={connections.refresh} />
        </>
      )}
      <YoursSections sorted={sorted} foldIncluded={filter !== "skills" && !search.trim()}
        onReconnect={connections.reconnect} onDisconnect={connections.disconnect}
        onShowAll={market ? yours : undefined} entries={visible} builtins={tools} connectors={connectors}
        onConnector={connections.openRow} onBuiltin={(id) => setView({ kind: "builtin", id })}
        onOpen={(e) => setView({ kind: e.kind === "plugin" ? "installed" : "detail", key: entryKey(e) })}
        onToggle={(e) => toggle(e.kind === "plugin" ? e : e.skill)}
        onRemove={(e) => setRemoveTarget(e.kind === "plugin" ? e : e.skill)}
      />
      {!market && loaded && !visible.length && !tools.length && !connectors.length && (
        <p className="text-sm text-[var(--muted)]">{search.trim() ? sk("noMatch", { name: search.trim() }) : sk("empty")}</p>
      )}
      {market ? (
        <DiscoverPane search={search} filter={filter} sorted={sorted} connectors={filter === "skills" ? [] : connections.cards}
          onOpen={(id) => setView({ kind: "plugin", id })} />
      ) : (
        <button type="button" className="flex w-fit items-center gap-1 text-sm text-[var(--accent)] hover:underline" onClick={browse}>
          {sk("browse")} <ArrowRightIcon className="h-4 w-4" />
        </button>
      )}
      {connections.dialog}
      {removeDialog}
    </div>
  );
}

function removeDescription(target: SkillInfo | PluginEntry): string {
  if ("info" in target) return sk("deleteAll", { count: target.skills.length });
  const skill = target;
  if (skill.source === "anthropic") return sk("deleteInstalled");
  return sk("deleteCustom");
}

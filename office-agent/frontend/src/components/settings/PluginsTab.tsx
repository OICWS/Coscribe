import { sk } from "../../lib/skillsCopy";
import { useState } from "react";
import { getBuiltinPlugins, getInstalledPlugins, getSkills, removeSkill, selectSkillSource, setSkillEnabled } from "../../lib/pluginRest";
import { useFetchOnActive } from "../../lib/useFetchOnActive";
import type { SkillInfo } from "../../types/plugins";
import { ConfirmDialog } from "../ConfirmDialog";
import { SearchIcon } from "../icons";
import { FetchRetry } from "./FetchRetry";
import { entryKey, entryMatches, inFilter, isSelected, listEntries, matches, skillKey, type ListEntry, type PluginFilter } from "./skills/helpers";
import { SegmentedControl } from "./SegmentedControl";
import { useConnectors } from "./useConnectors";
import { BuiltinView } from "./skills/BuiltinView";
import { YoursSections } from "./skills/YoursSections";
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
  const [search, setSearch] = useState("");
  const connections = useConnectors(start, tab, setTab, search);
  const refresh = () => { retry(); packages.retry(); };
  const [actionError, setActionError] = useState<string | null>(null);
  const [removeTarget, setRemoveTarget] = useState<SkillInfo | PluginEntry | null>(null);

  const toggle = async (target: SkillInfo | PluginEntry) => {
    if (!("info" in target ? target.skills.every(isSelected) : isSelected(target))) return;
    setActionError(null);
    // A plugin switches as one: every skill of it on, or every one off.
    const members = "info" in target ? target.skills : [target];
    for (const member of members) {
      const result = await setSkillEnabled(member.name, !target.enabled, member.source_id);
      if ("error" in result) { setActionError(result.error); break; }
    }
    retry();
  };

  const confirmRemove = async () => {
    if (!removeTarget) return;
    const target = removeTarget;
    setRemoveTarget(null);
    setActionError(null);
    const result = "info" in target ? await removeSkill(target.info.name, true, target.info.source_id) : await removeSkill(target.name, false, target.source_id);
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
  const entries = listEntries(skills, packages.data);
  return {
    skills, status, error, retry, packages, builtins, filter, setFilter, view, setView, tab, setTab, search, setSearch,
    connections, refresh, setActionError, setRemoveTarget, toggle, removeDialog, back, alert, entries,
  };
}

export function PluginsTab({ initialFilter, start, onCreateSkill, onOpenBrowser, onOpenWorkspaces }: PluginsTabProps) {
  const plugins = usePlugins(initialFilter, start);
  const { skills, retry, builtins, setFilter, view, setView, setTab, setSearch, connections, refresh,
    setActionError, setRemoveTarget, toggle, removeDialog, back, alert, entries } = plugins;
  if (connections.detail) return connections.detail;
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
    return <BuiltinView item={builtin} onBack={back} onChanged={builtins.retry}
      onOpenBrowser={onOpenBrowser} onOpenWorkspaces={onOpenWorkspaces} />;
  }

  const installed = view.kind === "installed" ? entries.find((e) => e.kind === "plugin" && entryKey(e) === view.key) : null;
  if (installed?.kind === "plugin") {
    return (
      <>
        {alert}
        <InstalledPluginView
          entry={installed} onBack={back}
          onOpenSkill={(skill) => setView({ kind: "detail", key: skillKey(skill) })}
          onToggle={() => toggle(installed)} onRemove={() => setRemoveTarget(installed)}
        />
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
          onSelect={async () => {
            if (!skill.source_id) return;
            setActionError(null);
            const result = await selectSkillSource(skill.name, skill.source_id);
            if ("error" in result) setActionError(result.error);
            else retry();
          }}
        />
        {removeDialog}
      </>
    );
  }

  return <PluginList plugins={plugins} onCreateSkill={onCreateSkill} />;
}

function PluginList({ plugins, onCreateSkill }: { plugins: ReturnType<typeof usePlugins>; onCreateSkill: () => void }) {
  const { status, error, retry, packages, builtins, filter, setFilter, setView, tab, setTab, search, setSearch,
    connections, setRemoveTarget, toggle, removeDialog, alert, entries } = plugins;
  const visible = entries.filter((e) => inFilter(e, filter) && entryMatches(search, e));
  const tools = filter === "skills" ? [] : builtins.data.filter((item) => matches(search, sk(item.id), item.id, sk(item.id, {}, "en"), ...item.tools));
  const connectors = filter === "skills" ? [] : connections.yours;
  const loaded = status === "success" && packages.status === "success" &&
    (filter === "skills" || (builtins.status === "success" && connections.status === "success"));
  const browse = () => { setTab("discover"); setSearch(""); };
  return (
    <div className="@container flex flex-col gap-5">
      <header className="flex flex-wrap items-center gap-3">
        <h2 className="mr-1 text-[22px] font-semibold @max-[355px]:sr-only">{sk("title")}</h2>
        <SegmentedControl<Tab> value={tab} onChange={setTab}
          options={[{ value: "yours", label: sk("yours") }, { value: "discover", label: sk("discover") }]} />
        <div className="ml-auto">
          <AddMenu onUpload={() => setView({ kind: "upload" })} onCreate={onCreateSkill}
            onBrowse={browse} onCustom={connections.onCustom} />
        </div>
      </header>
      <div className="flex flex-wrap items-center gap-2">
        <div className="flex h-9 min-w-0 flex-1 basis-56 items-center gap-2 rounded-lg border border-[var(--border)] bg-[var(--field-bg)] px-3 focus-within:border-[var(--focus)]">
          <SearchIcon className="h-4 w-4 shrink-0 text-[var(--muted)]" />
          <input type="search" aria-label={sk("search")} placeholder={sk("search")} value={search} onChange={(e) => setSearch(e.target.value)}
            className="min-w-0 flex-1 bg-transparent text-sm outline-none placeholder:text-[var(--muted)]" />
        </div>
        <SegmentedControl<PluginFilter> value={filter} onChange={setFilter} options={[
          { value: "all", label: sk("all") }, { value: "connectors", label: sk("connectors") }, { value: "skills", label: sk("skills") },
        ]} />
      </div>

      {alert}
      {connections.notice}
      {tab === "yours" ? (
        <>
          <FetchRetry status={status} error={error} onRetry={retry} />
          <FetchRetry status={packages.status} error={packages.error} onRetry={packages.retry} />
          {filter !== "skills" && (
            <>
              <FetchRetry status={builtins.status} error={builtins.error} onRetry={builtins.retry} />
              <FetchRetry status={connections.status} onRetry={connections.refresh} />
            </>
          )}
          <YoursSections entries={visible} builtins={tools} connectors={connectors}
            onConnector={connections.openRow} onBuiltin={(id) => setView({ kind: "builtin", id })}
            onOpen={(e) => setView({ kind: e.kind === "plugin" ? "installed" : "detail", key: entryKey(e) })}
            onToggle={(e) => toggle(e.kind === "plugin" ? e : e.skill)}
            onRemove={(e) => setRemoveTarget(e.kind === "plugin" ? e : e.skill)}
          />
          {loaded && !visible.length && !tools.length && !connectors.length && (
            <p className="text-sm text-[var(--muted)]">{search.trim() ? sk("noMatch", { name: search.trim() }) : sk("empty")}</p>
          )}
          <button type="button" className="w-fit text-sm text-[var(--accent)] hover:underline" onClick={browse}>{sk("browse")}</button>
        </>
      ) : (
        <>
          <DiscoverPane search={search} filter={filter} onOpen={(id) => setView({ kind: "plugin", id })} />
          {filter !== "skills" && connections.discover}
        </>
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

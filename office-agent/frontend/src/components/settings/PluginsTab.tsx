import { connectorCreationKey, uploadCreationKey, markCreated, useCreatedPlugins } from "./skills/createdPlugins";
import { sk } from "../../lib/skillsCopy";
import { useState } from "react";
import { getBuiltinPlugins, getInstalledPlugins, getSkills, removeSkill, setSkillEnabled } from "../../lib/pluginRest";
import { useFetchOnActive } from "../../lib/useFetchOnActive";
import type { SkillInfo } from "../../types/plugins";
import { ConfirmDialog } from "../ConfirmDialog";
import { ArrowRightIcon, ArrowLeftIcon } from "../icons";
import { FetchRetry } from "./FetchRetry";
import { entryKey, entryMatches, inFilter, isBuiltin, listEntries, matches, skillKey, type ListEntry, type PluginFilter } from "./skills/helpers";
import { usePluginPages, useListPosition, useMarketplace } from "./skills/usePluginPages";
import { PluginToolbar } from "./skills/PluginToolbar";
import { useConnectors } from "./useConnectors";
import { BuiltinView } from "./skills/BuiltinView";
import { YoursSections } from "./skills/YoursSections";
import { AddSourceForm } from "./skills/AddSourceForm";
import { ActiveFilter } from "./skills/PluginFilterMenu";
import { InstalledPluginView } from "./skills/InstalledPluginView";
import { SkillDetailView } from "./skills/SkillDetailView";
import { DiscoverPane, SourceManager } from "./skills/DiscoverPane";
import { PluginDetailView } from "./skills/PluginDetailView";
import { UploadSkillView } from "./skills/UploadSkillView";
import type { View } from "./skills/types";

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
  const [view, setView] = useState<View>({ kind: "list" });
  const navigation = usePluginPages(initialFilter, !!start);
  const marketplace = useMarketplace(navigation.page !== "settings");
  const entries = listEntries(skills, packages.data);
  const installed = view.kind === "installed"
    ? entries.find((e): e is PluginEntry => e.kind === "plugin" && entryKey(e) === view.key)
    : undefined;
  const connections = useConnectors(start, installed?.info.name ?? navigation.returnLabel, navigation.search, packages.retry);
  const refresh = () => {
    retry();
    packages.retry();
    if (marketplace.catalog.status !== "idle") marketplace.catalog.retry();
  };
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
    else {
      const key = uploadCreationKey("info" in target ? target.info : target);
      if (key) markCreated(key, false);
    }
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
    skills, status, error, retry, packages, builtins, view, setView, navigation, marketplace,
    connections, refresh, setActionError, setRemoveTarget, toggle, removeDialog, back, alert, entries, installed,
  };
}

type Plugins = ReturnType<typeof usePlugins>;

export function PluginsTab(props: PluginsTabProps) {
  const plugins = usePlugins(props.initialFilter, props.start);
  const market = plugins.navigation.page !== "settings";
  return (
    <div data-plugin-market={market || undefined} data-plugin-settings={!market || undefined}>
      {plugins.connections.detail ?? <PluginPage plugins={plugins} {...props} />}
    </div>
  );
}

function PluginPage({ plugins, onCreateSkill, onOpenBrowser, onOpenWorkspaces }: PluginsTabProps & { plugins: Plugins }) {
  const { skills, builtins, view, setView, navigation, marketplace, connections, refresh,
    setActionError, setRemoveTarget, toggle, removeDialog, back, alert, entries, installed } = plugins;
  const { returnLabel, page, reveal } = navigation;
  if (view.kind === "sources") return (
    <SourceManager marketplace={marketplace} backLabel={returnLabel} onBack={back}
      onAdd={() => setView({ kind: "source", fromManager: true })} />
  );
  if (view.kind === "source") return (
    <div className="flex flex-col gap-4">
      <button type="button" className="flex w-fit items-center gap-2 text-sm"
        onClick={() => view.fromManager ? setView({ kind: "sources" }) : back()}>
        <ArrowLeftIcon className="h-4 w-4" /> {view.fromManager ? sk("manageSources") : returnLabel}
      </button>
      <AddSourceForm onAdded={() => { marketplace.refresh(); reveal("market"); back(); }} />
    </div>
  );
  if (view.kind === "upload") {
    return <UploadSkillView backLabel={returnLabel} onBack={back} onUploaded={() => {
      back();
      reveal("settings");
      refresh();
    }} />;
  }
  if (view.kind === "plugin") return (
    <PluginDetailView id={view.id} onBack={back} backLabel={returnLabel} onAdded={refresh} onResolved={marketplace.catalog.retry} />
  );

  const builtin = view.kind === "builtin" ? builtins.data.find((item) => item.id === view.id) : null;
  if (builtin) {
    return <BuiltinView item={builtin} onBack={back} backLabel={returnLabel}
      onOpenBrowser={onOpenBrowser} onOpenWorkspaces={onOpenWorkspaces} />;
  }

  if (installed) {
    return (
      <>
        {alert}
        <InstalledPluginView
          entry={installed} onBack={back} backLabel={returnLabel} connectors={connections.rows} onConnector={connections.openRow} onCustom={connections.openDraft}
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
          skill={skill} backLabel={skill.plugin ?? returnLabel}
          onBack={() => { setActionError(null); setView(parent ? { kind: "installed", key: entryKey(parent) } : { kind: "list" }); }}
          onToggle={() => toggle(skill)} onRemove={() => setRemoveTarget(skill)}
        />
        {removeDialog}
      </>
    );
  }

  return <PluginList key={page} plugins={plugins} onCreateSkill={onCreateSkill} />;
}

function PluginList({ plugins, onCreateSkill }: { plugins: Plugins; onCreateSkill: () => void }) {
  const { status, error, retry, packages, builtins, setView, navigation, marketplace,
    connections, setRemoveTarget, toggle, removeDialog, alert, entries } = plugins;
  const { filter, search, sorted, scope, page, change, browse, showAll } = navigation;
  const position = useListPosition(navigation);
  const created = useCreatedPlugins();
  const mine = scope === "custom";
  // A partial row can show a connector-only package as disabled, or omit the
  // connector from a mixed package. Standalone rows can render immediately.
  const packagesReady = status === "success" && packages.status === "success";
  const visible = entries.filter((entry) => {
    if (entry.kind === "plugin" && !packagesReady) return false;
    if (!inFilter(entry, filter) || !entryMatches(search, entry)) return false;
    if (!mine) return true;
    if (entry.kind === "skill" && !entry.skill.plugin && entry.skill.origin === "local") return true;
    const key = uploadCreationKey(entry.kind === "skill" ? entry.skill : entry.info);
    return key !== null && created.has(key);
  });
  const tools = mine || filter === "skills" ? [] : builtins.data.filter((item) => matches(search, sk(item.id), item.id, sk(item.id, {}, "en"), ...item.tools));
  const connectors = filter === "skills" ? [] : connections.yours.filter((row) =>
    !mine || (!row.catalogEntry && created.has(connectorCreationKey(row.name))));
  const loaded = packagesReady &&
    (filter === "skills" || (builtins.status === "success" && connections.status === "success"));
  const preview = page === "market";
  const popular = page === "popular";
  const installed = page === "settings" || page === "yours";
  const Root = popular ? "section" : "div";
  return (
    <Root {...position} className="@container">
      <PluginToolbar navigation={navigation} onCreate={onCreateSkill} onCustom={connections.onCustom}
        onUpload={() => setView({ kind: "upload" })} onSource={() => setView({ kind: "source" })}
        onManage={() => setView({ kind: "sources" })} />
      <div className={`flex flex-col ${preview ? "gap-12 pt-7" : "gap-5 pt-2"} @max-sm:gap-5 @max-sm:pt-1`}>
        {scope && <ActiveFilter value={scope} onClear={() => change({ scope: null })} />}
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
        {(installed || (preview && !scope)) && <YoursSections sorted={sorted} allConnectors={connections.rows}
          expandDefault={filter === "skills" && visible.every(isBuiltin)} expanded={navigation.included}
          onExpand={search.trim() ? undefined : (section, show) => change({ included: { ...navigation.included, [section]: show } })}
          onReconnect={connections.reconnect} onRemoveConnector={connections.requestRemoval}
          onShowAll={preview ? () => showAll("yours") : undefined} entries={visible} builtins={tools} connectors={connectors}
          onConnector={connections.openRow} onBuiltin={(id) => setView({ kind: "builtin", id })}
          onOpen={(e) => setView({ kind: e.kind === "plugin" ? "installed" : "detail", key: entryKey(e) })}
          onToggle={(e) => toggle(e.kind === "plugin" ? e : e.skill)}
          onRemove={(e) => setRemoveTarget(e.kind === "plugin" ? e : e.skill)}
        />}
        {installed && loaded && !visible.length && !tools.length && !connectors.length && (
          <p className="text-sm text-[var(--muted)]">{search.trim() ? sk("noMatch", { name: search.trim() }) : sk(mine ? "noCreated" : "empty")}</p>
        )}
        {!installed && (
          <DiscoverPane navigation={navigation} marketplace={marketplace}
            connectors={filter === "skills" ? [] : connections.cards.filter((card) => scope !== "verified" || card.checkedAddress)}
            onOpen={(id) => setView({ kind: "plugin", id })} />
        )}
        {page === "settings" && (
          <button type="button" data-plugin-key="browse" className="flex w-fit items-center gap-1.5 text-left text-[var(--accent)] hover:underline @max-sm:text-sm" onClick={browse}>
            {sk("browse")} <ArrowRightIcon className="h-4 w-4" />
          </button>
        )}
      </div>
      {connections.dialog}
      {removeDialog}
    </Root>
  );
}

function removeDescription(target: SkillInfo | PluginEntry): string {
  if ("info" in target) return sk("deleteAll", { count: target.skills.length });
  const skill = target;
  if (skill.source === "anthropic") return sk("deleteInstalled");
  return sk("deleteCustom");
}

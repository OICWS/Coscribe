import { connectorCreationKey, markCreated } from "./skills/createdPlugins";
import { cx } from "../../lib/connectionsCopy";
import { useEffect, useState } from "react";
import {
  addMcpServer,
  bumpMcpVersion,
  getMcpCatalog,
  getMcpOAuthApps,
  getMcpServers,
  getNpmLatestVersion,
  reconnectMcpServer,
  removeMcpServer,
  setConnectorToolPolicies,
  signInMcpServer,
} from "../../lib/rest";
import type { ConnectorToolPolicy, McpCatalogEntry, McpOAuthApps, McpServersResponse } from "../../types/settings";
import { useFetchOnActive } from "../../lib/useFetchOnActive";
import { ConfirmDialog } from "../ConfirmDialog";
import { TrashIcon } from "../icons";
import { AddCustomConnectorDialog } from "./connectors/AddCustomConnectorDialog";
import { CatalogConnectorPage } from "./connectors/CatalogConnectorPage";
import { ConnectorDetail } from "./connectors/ConnectorDetail";
import { DiscoverCard } from "./connectors/DiscoverCard";
import { buildRows, findPinnedNpmPackage } from "./connectors/helpers";
import { NoticeText } from "./connectors/NoticeText";
import { notifyPendingChanged, pendingConnectorAdds, pendingConnectorRemovals, subscribePendingChanged } from "./connectors/pending";
import type { ConnectorRow, LocalServerArgs, Notice, RemoteServerArgs } from "./connectors/types";

import type { ConnectorDraft } from "../../types/plugins";
import type { Tab } from "./skills/types";
import { matches } from "./skills/helpers";
import { sk } from "../../lib/skillsCopy";

const EMPTY: { catalog: McpCatalogEntry[]; servers: McpServersResponse; apps: McpOAuthApps } = {
  catalog: [],
  servers: {},
  apps: { saved: [], redirect_uri: "" },
};

function useConnectorData(start: string | null) {
  const [, forceRender] = useState(0);
  const [openName, setOpenName] = useState<string | null>(start);
  const [message, setNotice] = useState<Notice | null>(null);

  useEffect(() => subscribePendingChanged(() => forceRender((n) => n + 1)), []);

  const {
    data: { catalog, servers, apps },
    status,
    retry: refresh,
  } = useFetchOnActive(
    true,
    () =>
      Promise.all([getMcpCatalog(), getMcpServers(), getMcpOAuthApps()]).then(([cat, srv, saved]) => ({
        catalog: cat,
        servers: srv,
        apps: saved,
      })),
    EMPTY,
  );

  // A slow server can finish connecting well after the tab opened, and
  // Settings has no push channel, so its live state is polled.
  const [liveServers, setLiveServers] = useState<McpServersResponse | null>(null);
  const pollLiveServers = () => {
    getMcpServers()
      .then(setLiveServers)
      .catch(() => {});
  };
  useEffect(() => {
    const id = setInterval(pollLiveServers, 4000);
    return () => clearInterval(id);
  }, []);
  const effectiveServers = liveServers ?? servers;

  const withPending = async (name: string, work: () => Promise<void>) => {
    pendingConnectorAdds.add(name);
    notifyPendingChanged();
    try {
      await work();
    } catch {
      setNotice({ text: sk("connectionError"), error: true });
    } finally {
      pendingConnectorAdds.delete(name);
      notifyPendingChanged();
      refresh();
      pollLiveServers();
    }
  };

  const setPolicies = async (name: string, policies: Record<string, ConnectorToolPolicy>) => {
    await setConnectorToolPolicies(name, policies);
    setLiveServers((current) => {
      const base = current ?? servers;
      const info = base[name];
      if (!info?.tools) return current;
      const tools = info.tools.map((t) => (t.name in policies ? { ...t, policy: policies[t.name] } : t));
      return { ...base, [name]: { ...info, tools } };
    });
    pollLiveServers();
  };

  const notice = message?.signin && effectiveServers[message.signin.name]?.connected ? null : message;

  const rows = buildRows(catalog, effectiveServers);
  const opened = openName ? rows.find((r) => r.name === openName) : undefined;
  const backToList = () => {
    setOpenName(null);
    setNotice(null);
  };

  return { rows, apps, notice, opened, status, refresh, setNotice, setOpenName, pollLiveServers, withPending, setPolicies, backToList };
}

function connectorActions(
  { apps, withPending, setNotice, setOpenName }: ReturnType<typeof useConnectorData>,
  refreshPackages: () => void,
) {
  const performAdd = (name: string, server: LocalServerArgs | RemoteServerArgs, manual = false) =>
    withPending(name, async () => {
      setNotice(null);
      const result = await addMcpServer(name, server);
      const rejected = Object.values(result.rejected);
      if (!rejected.length) {
        markCreated(connectorCreationKey(name), manual);
        refreshPackages();
      }
      if (rejected.length > 0) setNotice({ text: cx("rejected", { name: rejected[0] }), error: true });
      else if (result.signin) setNotice({ text: cx("loginMessage"), error: false, signin: { name, url: result.signin.url } });
      else if (result.connected) setNotice(null);
      else setNotice({ text: cx("saved", { name: result.error ? cx("detail", { name: result.error }) : cx("period") }), error: true });
    });

  const needsSetup = (entry: McpCatalogEntry) => entry.setup !== undefined && !apps.saved.includes(entry.setup.group);

  const connectCatalog = (entry: McpCatalogEntry) => {
    setOpenName(entry.name);
    if (entry.needs_config) {
      setNotice({ text: cx("needsKey", { name: entry.title ?? entry.name }), error: false });
      return;
    }
    if (entry.setup && !apps.saved.includes(entry.setup.group)) return;
    if (entry.server_url) {
      void performAdd(entry.name, { server_url: entry.server_url, auth: entry.auth, oauth_app: entry.setup?.group });
    }
    else void performAdd(entry.name, { command: entry.command ?? "", args: entry.args ?? [] });
  };

  const signIn = (name: string) =>
    withPending(name, async () => {
      const result = await signInMcpServer(name);
      if (result.signin) setNotice({ text: cx("loginMessage"), error: false, signin: { name, url: result.signin.url } });
      else if (result.connected) setNotice(null);
      else setNotice({ text: cx("signInFailed", { name: result.error ? cx("detail", { name: result.error }) : cx("period") }), error: true });
    });

  const reconnect = (name: string) =>
    withPending(name, async () => {
      const result = await reconnectMcpServer(name);
      setNotice(result.connected ? null : { text: cx("retryFailed", { name: result.error ? cx("detail", { name: result.error }) : cx("period") }), error: true });
    });

  const checkUpdate = async (pkg: string, current: string | undefined) => {
    const result = await getNpmLatestVersion(pkg);
    if ("error" in result) setNotice({ text: cx("updateFailed", { name: result.error }), error: true });
    else if (result.latest === current) setNotice({ text: cx("latest", { name: current }), error: false });
    else setNotice({ text: cx("available", { name: result.latest }), error: false, update: { pkg, version: result.latest } });
  };

  const applyUpdate = (name: string, pkg: string, version: string) =>
    withPending(name, async () => {
      const result = await bumpMcpVersion(name, pkg, version);
      setNotice(
        result.connected
          ? { text: cx("updated", { name: version }), error: false }
          : { text: cx("reconnectFailed", { name: result.error ? cx("detail", { name: result.error }) : cx("period") }), error: true },
      );
    });

  return { performAdd, needsSetup, connectCatalog, signIn, reconnect, checkUpdate, applyUpdate };
}

function useConnectorRemoval(
  { rows, setNotice, setOpenName, refresh, pollLiveServers }: ReturnType<typeof useConnectorData>,
  refreshPackages: () => void,
) {
  const [target, setTarget] = useState<ConnectorRow | null>(null);

  const confirm = async ({ name, serverInfo }: ConnectorRow) => {
    setTarget(null);
    if (pendingConnectorRemovals.has(name)) return;
    // Polling can replace a connection while the prompt is open. A change in
    // sign-in or tool status is fine, but a different endpoint needs a fresh choice.
    const current = rows.find((row) => row.name === name)?.serverInfo;
    if (
      !current || !serverInfo || current.server_url !== serverInfo.server_url || current.auth !== serverInfo.auth ||
      current.command !== serverInfo.command || JSON.stringify(current.args ?? []) !== JSON.stringify(serverInfo.args ?? [])
    ) {
      setNotice({ text: cx("removalChanged", { name }), error: true });
      return;
    }
    pendingConnectorRemovals.add(name);
    notifyPendingChanged();
    setNotice(null);
    try {
      await removeMcpServer(name);
    } catch {
      setNotice({ text: cx("removeFailed", { name }), error: true });
      return;
    } finally {
      pendingConnectorRemovals.delete(name);
      notifyPendingChanged();
    }
    markCreated(connectorCreationKey(name), false);
    setOpenName((open) => open === name ? null : open);
    refresh();
    pollLiveServers();
    refreshPackages();
  };

  if (!target) return { requestRemoval: setTarget, dialog: null };
  const name = target.title === target.name ? target.name : `${target.title} (${target.name})`;
  const host = target.serverInfo?.server_url && URL.parse(target.serverInfo.server_url)?.host;
  const dialog = (
    <ConfirmDialog
      title={cx("removeTitle")}
      description={
        <div className="[overflow-wrap:anywhere]">
          <p className="mb-2 font-medium">
            <bdi>{name}</bdi>
            {host && <span className="font-normal text-[var(--muted)]"> · <bdi>{host}</bdi></span>}
          </p>
          {cx("removeWarning")}
        </div>
      }
      details={{ icon: <TrashIcon className="size-5" />, closeLabel: cx("close"), hint: cx("removeHint") }}
      confirmLabel={cx("remove")}
      cancelLabel={cx("cancel")}
      onCancel={() => setTarget(null)}
      onConfirm={() => void confirm(target)}
    />
  );
  return { requestRemoval: setTarget, dialog };
}

export function useConnectors(
  start: string | null, tab: Tab, setTab: (tab: Tab) => void, search: string,
  refreshPackages: () => void, parentPlugin?: string,
) {
  const [adding, setAdding] = useState<{ initial?: ConnectorDraft } | null>(null);
  const data = useConnectorData(start);
  const removal = useConnectorRemoval(data, refreshPackages);
  const { rows, apps, notice, opened, status, refresh, setNotice, setOpenName, setPolicies, backToList } = data;
  const { performAdd, needsSetup, connectCatalog, signIn, reconnect, checkUpdate, applyUpdate } = connectorActions(data, refreshPackages);
  const backLabel = parentPlugin ?? sk(tab === "discover" ? "discover" : "yourSkills");
  let detail = null;
  // Discover is the store: a connector opened there shows its store page
  // whether or not it was added; Yours opens the page that manages it.
  if (opened?.catalogEntry && (tab === "discover" || !opened.serverInfo)) {
    detail = (
      <CatalogConnectorPage
        entry={opened.catalogEntry}
        info={opened.serverInfo}
        pending={pendingConnectorAdds.has(opened.name)}
        notice={notice}
        appSaved={opened.catalogEntry.setup ? apps.saved.includes(opened.catalogEntry.setup.group) : true}
        redirectUri={apps.redirect_uri}
        onSetupChanged={refresh}
        onBack={backToList}
        backLabel={backLabel}
        onConnect={() => connectCatalog(opened.catalogEntry!)}
        onSignIn={() => void signIn(opened.name)}
        onManage={() => setTab("yours")}
        onRemove={() => removal.requestRemoval(opened)}
      />
    );
  } else if (opened?.serverInfo) {
    const pinned = findPinnedNpmPackage(opened.serverInfo.args ?? []);
    detail = (
      <ConnectorDetail
        row={opened}
        pending={pendingConnectorAdds.has(opened.name)}
        notice={notice}
        onBack={backToList}
        backLabel={backLabel}
        onRemove={() => removal.requestRemoval(opened)}
        onReconnect={() => void reconnect(opened.name)}
        onSignIn={() => void signIn(opened.name)}
        onCheckUpdate={(pkg) => void checkUpdate(pkg, pinned?.version)}
        onApplyUpdate={(pkg, version) => void applyUpdate(opened.name, pkg, version)}
        onPolicies={(policies) => setPolicies(opened.name, policies)}
      />
    );
  }

  const visible = rows.filter((r: ConnectorRow) => matches(search, r.name, r.title, r.catalogEntry?.description ?? "", r.catalogEntry?.made_by ?? ""));
  const yours = visible.filter((r) => r.serverInfo !== null);
  const discover = visible.filter((r) => r.catalogEntry !== null);
  const openRow = (name: string) => {
    setNotice(null);
    setOpenName(name);
  };
  const cards = discover.flatMap(({ name, title, catalogEntry: entry, serverInfo }) => entry ? [{
    // A manually configured server can share a directory name but point elsewhere.
    checkedAddress: !!entry.server_url?.startsWith("https://") && (!serverInfo || serverInfo.server_url === entry.server_url),
    title, element: <DiscoverCard key={`server:${name}`} entry={entry} added={serverInfo !== null} needsSetup={needsSetup(entry)}
      pending={pendingConnectorAdds.has(name)} onOpen={() => openRow(name)}
      onAdd={() => needsSetup(entry) ? openRow(name) : connectCatalog(entry)}
    />,
  }] : []);
  const dialog = adding && (
    <AddCustomConnectorDialog
      initial={adding.initial}
      existing={rows.map((r) => r.name)}
      onClose={() => setAdding(null)}
      onAdd={(name, server) => {
        setAdding(null);
        setOpenName(name);
        void performAdd(name, server, !adding.initial);
      }}
    />
  );
  const removing = !!opened && pendingConnectorRemovals.has(opened.name);
  return {
    detail: detail && (
      <>
        {removing && <p role="status" className="text-sm text-[var(--muted)]">{cx("removing")}</p>}
        <div inert={removing} className="contents">{detail}</div>
        {removal.dialog}
      </>
    ),
    dialog: removal.dialog ?? dialog, yours, rows, openRow, status, refresh, requestRemoval: removal.requestRemoval, reconnect,
    onCustom: () => setAdding({}),
    openDraft: (initial: ConnectorDraft) => setAdding({ initial }),
    notice: notice && <NoticeText notice={notice} />,
    cards,
  };
}

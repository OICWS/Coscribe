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
import { FetchRetry } from "./FetchRetry";
import { useFetchOnActive } from "../../lib/useFetchOnActive";
import { AddCustomConnectorDialog } from "./connectors/AddCustomConnectorDialog";
import { CatalogConnectorPage } from "./connectors/CatalogConnectorPage";
import { ConnectorDetail } from "./connectors/ConnectorDetail";
import { DiscoverCard } from "./connectors/DiscoverCard";
import { buildRows, findPinnedNpmPackage } from "./connectors/helpers";
import { NoticeText } from "./connectors/NoticeText";
import { notifyPendingChanged, pendingConnectorAdds, subscribePendingChanged } from "./connectors/pending";
import type { ConnectorRow, LocalServerArgs, Notice, RemoteServerArgs } from "./connectors/types";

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
    setLiveServers((current) => {
      const base = current ?? servers;
      const info = base[name];
      if (!info?.tools) return current;
      const tools = info.tools.map((t) => (t.name in policies ? { ...t, policy: policies[t.name] } : t));
      return { ...base, [name]: { ...info, tools } };
    });
    try {
      await setConnectorToolPolicies(name, policies);
    } catch {
      setNotice({ text: cx("permissionFailed"), error: true });
    }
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

function connectorActions({ apps, withPending, setNotice, setOpenName, refresh, pollLiveServers }: ReturnType<typeof useConnectorData>) {
  const performAdd = (name: string, server: LocalServerArgs | RemoteServerArgs) =>
    withPending(name, async () => {
      setNotice(null);
      const result = await addMcpServer(name, server);
      const rejected = Object.values(result.rejected);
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

  const disconnect = async (name: string) => {
    try {
      await removeMcpServer(name);
    } catch {
      setNotice({ text: sk("connectionError"), error: true });
      return;
    }
    setOpenName(null);
    setNotice(null);
    refresh();
    pollLiveServers();
  };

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

  return { performAdd, needsSetup, connectCatalog, signIn, disconnect, reconnect, checkUpdate, applyUpdate };
}

export function useConnectors(start: string | null, tab: Tab, setTab: (tab: Tab) => void, search: string) {
  const [adding, setAdding] = useState(false);
  const data = useConnectorData(start);
  const { rows, apps, notice, opened, status, refresh, setNotice, setOpenName, setPolicies, backToList } = data;
  const { performAdd, needsSetup, connectCatalog, signIn, disconnect, reconnect, checkUpdate, applyUpdate } = connectorActions(data);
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
        onConnect={() => connectCatalog(opened.catalogEntry!)}
        onSignIn={() => void signIn(opened.name)}
        onManage={() => setTab("yours")}
        onDisconnect={() => void disconnect(opened.name)}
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
        onDisconnect={() => void disconnect(opened.name)}
        onReconnect={() => void reconnect(opened.name)}
        onSignIn={() => void signIn(opened.name)}
        onCheckUpdate={(pkg) => void checkUpdate(pkg, pinned?.version)}
        onApplyUpdate={(pkg, version) => void applyUpdate(opened.name, pkg, version)}
        onPolicies={(policies) => void setPolicies(opened.name, policies)}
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
  const catalogView = (
    <div className="flex flex-col gap-4">
      <h3 className="flex items-center gap-2 text-[17px] font-medium">
        {sk("connectors")} <span className="rounded-md bg-[var(--card-bg)] px-1.5 text-xs text-[var(--muted)]">{discover.length}</span>
      </h3>
      {discover.length === 0 ? (
        <p className="text-sm text-[var(--muted)]">{cx("noResults", { name: search.trim() })}</p>
      ) : (
        <div className="grid grid-cols-1 gap-3 @xl:grid-cols-2">
          {discover.map(({ name, catalogEntry: entry, serverInfo }) => entry && (
            <DiscoverCard key={name} entry={entry} added={serverInfo !== null} needsSetup={needsSetup(entry)}
              pending={pendingConnectorAdds.has(name)} onOpen={() => openRow(name)}
              onAdd={() => needsSetup(entry) ? openRow(name) : connectCatalog(entry)}
            />
          ))}
        </div>
      )}
      <p className="text-xs text-[var(--muted)]">{cx("hint")}</p>
    </div>
  );
  const dialog = adding && (
    <AddCustomConnectorDialog
      existing={rows.map((r) => r.name)}
      onClose={() => setAdding(false)}
      onAdd={(name, server) => {
        setAdding(false);
        setOpenName(name);
        void performAdd(name, server);
      }}
    />
  );
  return {
    detail, dialog, yours, openRow, status, refresh,
    onCustom: () => setAdding(true),
    notice: notice && <NoticeText notice={notice} />,
    discover: status === "success" ? catalogView : <FetchRetry status={status} onRetry={refresh} />,
  };
}

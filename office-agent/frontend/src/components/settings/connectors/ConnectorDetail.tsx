import { cx } from "../../../lib/connectionsCopy";
import type { ConnectorToolPolicy } from "../../../types/settings";
import { useState } from "react";
import { sk } from "../../../lib/skillsCopy";
import { PluginHeader } from "../skills/PluginHeader";
import { tabClass } from "../skills/helpers";
import { ConnectorIcon } from "../ConnectorIcon";
import { primaryButtonClass, secondaryButtonClass } from "../SettingRow";
import { ConnectorMenu } from "./ConnectorMenu";
import { findPinnedNpmPackage } from "./helpers";
import { NoticeText } from "./NoticeText";
import { ToolGroup } from "./ToolPolicies";
import type { ConnectorRow, Notice } from "./types";

function ConnectorTabs({ permissions, setPermissions }: { permissions: boolean; setPermissions: (value: boolean) => void }) {
  return (
    <div className="flex flex-wrap border-b border-[var(--border)]">
      <button type="button" aria-pressed={!permissions} className={tabClass(!permissions)} onClick={() => setPermissions(false)}>{sk("overview")}</button>
      <button type="button" aria-pressed={permissions} className={tabClass(permissions)} onClick={() => setPermissions(true)}>{cx("permissions")}</button>
    </div>
  );
}

function ConnectorOverview({ row }: { row: ConnectorRow }) {
  const info = row.serverInfo!;
  const tools = info.tools ?? [];
  return (
    <div className="flex flex-col gap-2">
      {row.catalogEntry && <p className="text-[15px] leading-relaxed">{row.catalogEntry.description}</p>}
      <p className="text-sm text-[var(--muted)]">{info.server_url ? cx("web") : cx("local")} · {row.name}</p>
      {info.connected && <p className="text-sm">{cx("connected")} · {cx("tools")} ({tools.length})</p>}
      {tools.length > 0 && (
        <div className="flex flex-wrap gap-1.5">
          {tools.map((tool) => <code key={tool.name} className="break-all rounded bg-[var(--card-bg)] px-1.5 py-1 text-xs">{tool.name}</code>)}
        </div>
      )}
    </div>
  );
}

/** An added connector: its tools and what each may do, and Disconnect. */
export function ConnectorDetail({
  row,
  pending,
  notice,
  onBack,
  onDisconnect,
  onReconnect,
  onSignIn,
  onCheckUpdate,
  onApplyUpdate,
  onPolicies,
}: {
  row: ConnectorRow;
  pending: boolean;
  notice: Notice | null;
  onBack: () => void;
  onDisconnect: () => void;
  onReconnect: () => void;
  onSignIn: () => void;
  onCheckUpdate: (pkg: string) => void;
  onApplyUpdate: (pkg: string, version: string) => void;
  onPolicies: (policies: Record<string, ConnectorToolPolicy>) => void;
}) {
  const info = row.serverInfo!;
  const pinned = findPinnedNpmPackage(info.args ?? []);
  const [permissions, setPermissions] = useState(false);
  const source = row.catalogEntry ? sk("origin_official") : sk(info.server_url ? "origin_custom" : "origin_local");
  const address = info.server_url ? URL.parse(info.server_url)?.host : pinned?.name || info.command;
  const tools = info.tools ?? [];
  return (
    <div className="flex flex-col gap-5">
      <PluginHeader name={row.title} source={[source, sk("connector"), address].filter(Boolean).join(" · ")}
        onBack={onBack} icon={<ConnectorIcon name={row.name} title={row.title} size="md" />}>
        <button type="button" className={secondaryButtonClass} onClick={onDisconnect}>
          {cx("disconnect")}
        </button>
        <ConnectorMenu
          pinned={pinned !== null}
          onReconnect={onReconnect}
          onCheckUpdate={() => pinned && onCheckUpdate(pinned.name)}
        />
      </PluginHeader>
      {info.connected && <ConnectorTabs permissions={permissions} setPermissions={setPermissions} />}
      {(!permissions || !info.connected) && <ConnectorOverview row={row} />}
      {notice && !(notice.signin && info.signin) && <NoticeText notice={notice} onApplyUpdate={onApplyUpdate} />}

      {!info.connected ? (
        <div className="flex flex-wrap items-center gap-3 rounded-xl border border-[var(--border)] px-4 py-3 text-sm">
          <span className="flex-1 text-[var(--muted)]">
            {pending
              ? cx("busy")
              : info.secret_error
                ? info.secret_error
                : info.signin
                  ? cx("waiting")
                  : info.auth === "oauth"
                    ? (info.signin_error ?? cx("signedOut"))
                    : cx("offline")}
          </span>
          {info.signin && (
            <a href={info.signin.url} target="_blank" rel="noreferrer" className="text-[var(--accent)] hover:underline">
              {cx("openLogin")}
            </a>
          )}
          {info.signin ? (
            <button type="button" className={secondaryButtonClass} disabled={pending} onClick={onSignIn}>
              {cx("restart")}
            </button>
          ) : (
            <>
              <button type="button" className={secondaryButtonClass} disabled={pending} onClick={onReconnect}>
                {cx("retry")}
              </button>
              {info.auth === "oauth" && (
                <button type="button" className={primaryButtonClass} disabled={pending} onClick={onSignIn}>
                  {cx("signin")}
                </button>
              )}
            </>
          )}
        </div>
      ) : permissions && (
        <section className="flex flex-col">
          <h3 className="text-[15px] font-semibold">{cx("permissions")}</h3>
          <p className="mt-1 text-sm text-[var(--muted)]">
            {cx("permissionHint")}
          </p>
          <div className="mt-3 flex flex-col divide-y divide-[var(--border)]">
            <ToolGroup title={cx("read")} tools={tools.filter((t) => t.read_only)} onChange={onPolicies} />
            <ToolGroup title={cx("write")} tools={tools.filter((t) => !t.read_only)} onChange={onPolicies} />
          </div>
        </section>
      )}
    </div>
  );
}

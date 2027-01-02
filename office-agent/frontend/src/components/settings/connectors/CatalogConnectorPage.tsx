import { cx } from "../../../lib/connectionsCopy";
import { useState } from "react";
import type { McpCatalogEntry, McpServerInfo } from "../../../types/settings";
import { CheckIcon, ExternalLinkIcon } from "../../icons";
import { sk } from "../../../lib/skillsCopy";
import { PluginHeader } from "../skills/PluginHeader";
import { friendlySignInError } from "../../../lib/connectorSetup";
import { ConnectorIcon } from "../ConnectorIcon";
import { ConnectorSetup } from "../ConnectorSetup";
import { primaryButtonClass, secondaryButtonClass } from "../SettingRow";
import { catalogNameConflict, findPinnedNpmPackage } from "./helpers";
import { NoticeText } from "./NoticeText";
import type { Notice } from "./types";

const TOOLS_SHOWN = 18;

const PENDING_BUTTON = "inline-flex min-w-[5.5rem] items-center justify-center disabled:opacity-100 disabled:hover:bg-[var(--primary)]";
const SPINNER =
  "h-4 w-4 animate-spin rounded-full border-2 border-[color-mix(in_srgb,var(--primary-fg)_30%,transparent)] border-t-[var(--primary-fg)] motion-reduce:animate-none";

const infoLabel = "text-xs font-medium uppercase tracking-wide text-[var(--muted)]";

function ExternalLink({ href, children }: { href: string; children: string }) {
  return (
    <a
      href={href}
      target="_blank"
      rel="noreferrer"
      className="inline-flex w-fit items-center gap-1 text-[var(--accent)] underline-offset-2 hover:underline"
    >
      {children}
      <ExternalLinkIcon className="h-3.5 w-3.5" />
    </a>
  );
}

/** A connector in the marketplace, before and after setup. */
export function CatalogConnectorPage({
  entry,
  info: saved,
  pending,
  notice,
  appSaved,
  redirectUri,
  onSetupChanged,
  onBack,
  backLabel,
  onConnect,
  onSignIn,
  onManage,
  onRemove,
}: {
  entry: McpCatalogEntry;
  /** The saved connection with this key can point to another service. */
  info: McpServerInfo | null;
  pending: boolean;
  notice: Notice | null;
  /** Whether the app this service needs (if any) has been registered and saved. */
  appSaved: boolean;
  redirectUri: string;
  onSetupChanged: () => void;
  onBack: () => void;
  backLabel: string;
  onConnect: () => void;
  onSignIn: () => void;
  onManage: () => void;
  onRemove: () => void;
}) {
  const title = entry.title ?? entry.name;
  const pkg = findPinnedNpmPackage(entry.args ?? []);
  const tools = entry.tools ?? [];
  const [allTools, setAllTools] = useState(false);
  const conflict = catalogNameConflict(entry, saved);
  const info = conflict ? null : saved;
  const shown = allTools ? tools : tools.slice(0, TOOLS_SHOWN);
  const needsSetup = entry.setup !== undefined && !appSaved;
  const offline = info && !info.signin && !info.connected && !pending;
  const showError = (text: string) => (entry.setup ? friendlySignInError(text, entry.setup, redirectUri) : text);
  let feedback = info?.signin ? null : notice;
  if (notice?.error) feedback = { ...notice, text: showError(notice.text) };
  else if (offline) feedback = { error: true, text: showError(info.secret_error ?? info.signin_error ?? cx("disconnected")) };
  const address = entry.server_url ?? (pkg ? `${pkg.name} ${pkg.version}` : `${entry.command ?? ""} ${(entry.args ?? []).join(" ")}`);
  return (
    <div className="flex flex-col gap-6">
      <PluginHeader onBack={onBack} backLabel={backLabel} name={title}
        source={[sk("origin_official"), sk("connector"), entry.made_by].filter(Boolean).join(" · ")}
        icon={<ConnectorIcon name={entry.name} title={title} size="md" />}>
        {conflict ? (
          <span className="text-sm text-[var(--muted)]">{cx("nameInUse")}</span>
        ) : info?.connected && !pending ? (
          <>
            <span className="flex items-center gap-1.5 px-2 text-sm text-[var(--muted)]">
              <CheckIcon className="h-4 w-4" /> {cx("connected")}
            </span>
            <button type="button" className={secondaryButtonClass} onClick={onManage}>
              {cx("manage")}
            </button>
          </>
        ) : info?.signin ? (
          <button type="button" className={secondaryButtonClass} disabled={pending} onClick={onSignIn}>
            {cx("restart")}
          </button>
        ) : info && !pending ? (
          <button type="button" className={primaryButtonClass} onClick={info.auth === "oauth" ? onSignIn : onConnect}>
            {info.auth === "oauth" ? cx("signin") : cx("reconnect")}
          </button>
        ) : needsSetup ? (
          <button
            type="button"
            className={primaryButtonClass}
            onClick={() => document.getElementById(`setup-${entry.name}`)?.scrollIntoView({ behavior: "smooth", block: "center" })}
          >
            {cx("setup")}
          </button>
        ) : (
          <button
            type="button"
            disabled={pending} aria-busy={pending}
            className={`${primaryButtonClass} ${pending ? PENDING_BUTTON : ""}`}
            onClick={onConnect}
          >
            {pending ? <span aria-label={cx("connecting")} className={SPINNER} /> : cx("connect")}
          </button>
        )}
        {info && !pending && (
          <button type="button" className={secondaryButtonClass} onClick={onRemove}>
            {cx("removeConnector")}
          </button>
        )}
      </PluginHeader>
      <p className="text-[15px] leading-relaxed">{entry.description}</p>
      {info?.signin && (
        <p role="status" className="text-sm text-[var(--muted)]">
          {cx("waiting")}{" "}
          <a href={info.signin.url} target="_blank" rel="noreferrer" className="text-[var(--accent)] hover:underline">
            {cx("openLogin")}
          </a>
        </p>
      )}
      {conflict && (
        <p role="status" className="rounded-lg bg-[var(--card-bg)] p-3 text-sm leading-relaxed [overflow-wrap:anywhere]">
          {cx("nameInUseHint", { name: entry.name })}
        </p>
      )}
      {!conflict && feedback && <NoticeText notice={feedback} />}
      {!conflict && entry.setup && (
        <ConnectorSetup entry={entry} setup={entry.setup} saved={appSaved} redirectUri={redirectUri} onChanged={onSetupChanged} />
      )}
      {entry.about && <p className="max-w-[46rem] text-[15px] leading-relaxed">{entry.about}</p>}

      <section>
        <h3 className="flex items-center gap-2 text-xl font-semibold">
          {cx("tools")}
          {tools.length > 0 && (
            <span className="rounded-md bg-[var(--card-bg)] px-1.5 text-xs font-normal text-[var(--muted)]">{tools.length}</span>
          )}
        </h3>
        {tools.length > 0 ? (
          <>
            <div className="mt-3 grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-3">
              {shown.map((tool) => (
                <span key={tool} className="truncate rounded-lg bg-[var(--card-bg)] px-3 py-1.5 text-[13px]" title={tool}>
                  {tool}
                </span>
              ))}
            </div>
            {tools.length > TOOLS_SHOWN && (
              <button
                type="button"
                className="mt-3 text-sm text-[var(--accent)] hover:underline"
                onClick={() => setAllTools((v) => !v)}
              >
                {allTools ? cx("less") : cx("all", { name: tools.length })}
              </button>
            )}
            <p className="mt-3 text-xs text-[var(--muted)]">
              {entry.tools_from === "service"
                ? cx("last")
                : cx("docs")}{" "}
              {cx("choose")}
            </p>
          </>
        ) : (
          <p className="mt-2 text-sm text-[var(--muted)]">
            {cx("noList")}
          </p>
        )}
      </section>

      <div className="grid grid-cols-1 gap-x-12 gap-y-6 border-t border-[var(--border)] pt-6 text-sm sm:grid-cols-2">
        {entry.made_by && (
          <div className="flex flex-col gap-1">
            <div className={infoLabel}>{cx("maker")}</div>
            {entry.homepage ? <ExternalLink href={entry.homepage}>{entry.made_by}</ExternalLink> : <div>{entry.made_by}</div>}
          </div>
        )}
        <div className="flex flex-col gap-1">
          <div className={infoLabel}>{entry.server_url ? cx("address") : pkg ? cx("package") : cx("command")}</div>
          <div className="break-all font-mono text-[13px]">{address}</div>
        </div>
        {entry.category && (
          <div className="flex flex-col gap-1">
            <div className={infoLabel}>{cx("category")}</div>
            <span className="w-fit rounded-lg border border-[var(--border)] px-2.5 py-1 text-[13px]">{entry.category}</span>
          </div>
        )}
        <div className="flex flex-col gap-1">
          <div className={infoLabel}>{cx("login")}</div>
          <div>{entry.auth === "oauth" ? cx("required") : cx("optional")}</div>
        </div>
        {entry.links && entry.links.length > 0 && (
          <div className="flex flex-col gap-1">
            <div className={infoLabel}>{cx("info")}</div>
            {entry.links.map((link) => (
              <ExternalLink key={link.url} href={link.url}>
                {link.label}
              </ExternalLink>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

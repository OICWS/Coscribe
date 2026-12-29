import { pv } from "../../lib/privacyCopy";
import { t } from "../../lib/i18n";
import { useEffect, useState } from "react";
import { ToggleSwitch } from "../ToggleSwitch";
import { sk } from "../../lib/skillsCopy";
import { threadLabel } from "../../lib/threadStatus";
import { linkPreference, canClearBrowsingData, clearBrowsingData, type ChatSiteGrant } from "../../lib/electron";
import { deleteSecret, getSecrets, getThreads, saveSecret } from "../../lib/rest";
import { useFetchOnActive } from "../../lib/useFetchOnActive";
import type { SecretInfo, SecretsResponse } from "../../types/settings";
import { ConfirmDialog } from "../ConfirmDialog";
import { AlertCircleIcon, ArrowRightIcon, LockIcon, MessageCircleIcon, PlusIcon, ShieldCheckIcon } from "../icons";
import { FetchRetry } from "./FetchRetry";
import { loginName } from "./loginName";
import { SettingRow, SettingRows, fieldClass, primaryButtonClass, secondaryButtonClass } from "./SettingRow";

const EMPTY: SecretsResponse = { keychain: true, secrets: [] };
const cardClass = "rounded-xl border border-[var(--border)] bg-[var(--field-bg)] p-4 @lg:p-5";
const labelClass = "flex min-w-0 flex-col gap-1.5 text-sm";

/** A saved login is a secret with a user name (decision 0064); its first host is its site. */
type Login = SecretInfo & { username: string };

const isLogin = (secret: SecretInfo): secret is Login => Boolean(secret.username);

function LoginForm({ login, taken, onDone, onCancel }: { login: Login | null; taken: Set<string>; onDone: () => void; onCancel: () => void }) {
  const [site, setSite] = useState("");
  const [username, setUsername] = useState(login?.username ?? "");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const host = site.trim().toLowerCase().replace(/^https?:\/\//, "").replace(/[/?#].*$/, "");

  const save = async () => {
    setSaving(true);
    setError(null);
    const name = login?.name ?? loginName(host, taken);
    const body: { value?: string; hosts: string[]; username: string } = { hosts: login?.hosts ?? [host], username: username.trim() };
    if (password) body.value = password;
    const result = await saveSecret(name, body);
    setSaving(false);
    if ("error" in result) setError(result.error);
    else onDone();
  };

  const ready = (login !== null || host !== "") && username.trim() !== "" && (login !== null || password !== "");
  const title = login ? pv("editLogin", { name: login.hosts[0] }) : pv("newLogin");
  return (
    <section className="border-t border-[var(--border)] pt-4" aria-label={title}>
      <h3 className="break-words text-[15px] font-semibold">{title}</h3>
      <div className="mt-4 grid grid-cols-1 gap-4 @lg:grid-cols-2">
        {!login && (
          <label className={`${labelClass} @lg:col-span-2`}>
            {pv("site")}
            <input className={`${fieldClass} min-w-0`} value={site} placeholder="oa.example.com" autoComplete="off" spellCheck={false} onChange={(e) => setSite(e.target.value)} />
            <span className="text-xs leading-relaxed text-[var(--muted)]">{pv("siteHint")}</span>
          </label>
        )}
        <label className={labelClass}>
          {pv("username")}
          <input className={`${fieldClass} min-w-0`} value={username} placeholder={pv("usernamePlaceholder")} autoComplete="off" spellCheck={false} onChange={(e) => setUsername(e.target.value)} />
        </label>
        <label className={labelClass}>
          {pv("password")}
          <input className={`${fieldClass} min-w-0`} type="password" value={password} autoComplete="new-password" placeholder={login ? pv("unchanged") : pv("passwordPlaceholder")} onChange={(e) => setPassword(e.target.value)} />
          <span className="text-xs leading-relaxed text-[var(--muted)]">{pv("passwordHint")}</span>
        </label>
        {error && <p role="alert" className="break-words text-sm text-[var(--danger)] @lg:col-span-2">{error}</p>}
        <div className="flex flex-wrap justify-end gap-2 @lg:col-span-2">
          <button type="button" className={secondaryButtonClass} onClick={onCancel}>{pv("cancel")}</button>
          <button type="button" className={primaryButtonClass} disabled={!ready || saving} onClick={() => void save()}>{saving ? pv("saving") : pv("save")}</button>
        </div>
      </div>
    </section>
  );
}

function LoginSecurity() {
  return (
    <div className="flex items-start gap-3 rounded-lg bg-[var(--card-bg)] p-3.5 text-sm leading-relaxed">
      <ShieldCheckIcon aria-hidden="true" className="mt-0.5 h-5 w-5 shrink-0 text-[var(--muted)]" />
      <div className="min-w-0 space-y-1">
        <h3 className="font-semibold">{pv("loginSecurity")}</h3>
        <p className="text-[var(--muted)]">{pv("loginHint")}</p>
        <p className="text-[var(--muted)]">{pv("grantLogin")}</p>
      </div>
    </div>
  );
}

function EmptyLogins() {
  return (
    <div className="flex flex-col items-center gap-2 px-2 py-4 text-center">
      <div className="mb-1 rounded-xl border border-[var(--border)] bg-[var(--card-bg)] p-3 text-[var(--muted)]"><LockIcon aria-hidden="true" className="h-5 w-5" /></div>
      <p className="text-sm font-semibold">{pv("noLogins")}</p>
      <p className="text-sm text-[var(--muted)]">{pv("noLoginsHint")}</p>
    </div>
  );
}

function ClearBrowsingData() {
  const [cleared, setCleared] = useState(false);
  const clear = async () => {
    setCleared(await clearBrowsingData());
  };
  return (
    <section data-setting-label={t("browsing")} className={`${cardClass} flex flex-wrap items-center gap-4`}>
      <div className="min-w-0 flex-1 basis-full @lg:basis-0">
        <h3 data-setting-name className="relative text-[17px] font-semibold">{t("browsing")}</h3>
        <p className="mt-1 text-sm leading-relaxed text-[var(--muted)]">{pv("clearHint")}</p>
      </div>
      <div className="flex flex-wrap items-center gap-2 @lg:justify-end">
        {cleared && <span className="text-sm text-[var(--muted)]">{pv("cleared")}</span>}
        <button type="button" className={secondaryButtonClass} onClick={() => void clear()}>{pv("clear")}</button>
      </div>
    </section>
  );
}

function OpenLinksRow() {
  const preference = linkPreference();
  const [enabled, setEnabled] = useState<boolean>();
  const [saving, setSaving] = useState(false);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let active = true;
    preference?.().then((value) => { if (active) setEnabled(value); }, () => { if (active) setFailed(true); });
    return () => { active = false; };
  }, [preference]);
  const toggle = async () => {
    if (!preference || enabled === undefined || saving) return;
    setSaving(true);
    setFailed(false);
    try {
      setEnabled(await preference(!enabled));
    } catch {
      setFailed(true);
    } finally {
      setSaving(false);
    }
  };
  return <SettingRow label={t("openLinksInBuiltIn")}
    description={<>{sk(preference ? "linksHint" : "linksDesktop")}
      {failed && <span role="alert" className="block text-[var(--danger)]">{sk("linksError")}</span>}
    </>}
    control={preference && <ToggleSwitch label={t("openLinksInBuiltIn")} on={!!enabled} disabled={enabled === undefined || saving} onClick={toggle} />}
  />;
}

function getChatSiteGrants(): Promise<ChatSiteGrant[]> {
  return window.coscribeDesktop?.getChatSiteGrants?.() ?? Promise.resolve([]);
}

function ChatSiteGrants({ active }: { active: boolean }) {
  const { data: grants, status, retry } = useFetchOnActive(active, getChatSiteGrants, []);
  const [titles, setTitles] = useState(new Map<string, string>());
  const [saving, setSaving] = useState(false);
  const [failed, setFailed] = useState(false);
  const hasGrants = grants.length > 0;

  // A missing or slow chat list must never prevent revocation by ID.
  useEffect(() => {
    if (!hasGrants) return;
    let current = true;
    void getThreads().then((threads) => {
      if (!current) return;
      const labels = new Map(threads.map((thread) => [thread.thread_id, threadLabel(thread)]));
      const seen = new Set<string>();
      const duplicates = new Set<string>();
      for (const label of labels.values()) {
        if (seen.has(label)) duplicates.add(label);
        seen.add(label);
      }
      for (const [id, label] of labels) if (duplicates.has(label)) labels.set(id, `${label} · ${id}`);
      setTitles(labels);
    }).catch(() => undefined);
    return () => { current = false; };
  }, [hasGrants]);

  const revoke = async (grant: ChatSiteGrant) => {
    setSaving(true);
    setFailed(false);
    try {
      await window.coscribeDesktop.revokeChatSiteGrant(grant.threadId, grant.site);
      retry();
    } catch {
      setFailed(true);
    } finally {
      setSaving(false);
    }
  };

  if (status === "error") return <FetchRetry status={status} error={pv("chatGrants")} onRetry={retry} />;
  if (!hasGrants) return null;
  return (
    <section className={cardClass}>
      <h3 className="text-[17px] font-semibold">{pv("chatGrants")}</h3>
      <p className="mt-1 text-sm leading-relaxed text-[var(--muted)]">{pv("chatGrantsHint")}</p>
      <ul className="mt-2 divide-y divide-[var(--border)]" aria-label={pv("chatGrants")}>
        {grants.map((grant) => {
          const { threadId, site } = grant;
          const chat = titles.get(threadId) || threadId;
          return (
            <li key={`${threadId}:${site}`} className="flex items-center gap-3 py-2 last:pb-0">
              <div className="grid min-w-0 flex-1 gap-1 text-sm @lg:grid-cols-2 @lg:gap-4">
                <span className="break-all font-mono">{site}</span>
                <span className="flex min-w-0 items-center gap-2 text-[var(--muted)]">
                  <MessageCircleIcon aria-hidden="true" className="h-4 w-4 shrink-0" />
                  <span className="truncate" title={chat}>{chat}</span>
                </span>
              </div>
              <button type="button" className={secondaryButtonClass} disabled={saving || status === "loading"}
                aria-label={pv("revokeSite", { site, chat })} onClick={() => void revoke(grant)}>{pv("revoke")}</button>
            </li>
          );
        })}
      </ul>
      {failed && <p role="alert" className="mt-2 text-sm text-[var(--danger)]">{pv("revokeFailed")}</p>}
    </section>
  );
}

export function BrowserTab({ active, onOpenWorkspaces }: { active: boolean; onOpenWorkspaces: () => void }) {
  const { data, status, error, retry } = useFetchOnActive(active, getSecrets, EMPTY);
  const [form, setForm] = useState<{ login: Login | null } | null>(null);
  const [removing, setRemoving] = useState<Login | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const logins = data.secrets.filter(isLogin);
  // A new login's name must be free among the secrets as they are now, not a placeholder list.
  const loaded = status === "success" && data.keychain;

  const finished = () => {
    setForm(null);
    retry();
  };
  const confirmRemove = async () => {
    if (!removing) return;
    const target = removing;
    setRemoving(null);
    setActionError(null);
    const result = await deleteSecret(target.name);
    if ("error" in result) setActionError(result.error);
    retry();
  };

  return (
    <div className="@container flex flex-col gap-5">
      <header>
        <h2 className="text-[22px] font-semibold">{pv("browser")}</h2>
        <p className="mt-1 text-sm leading-relaxed text-[var(--muted)]">{pv("browserDescription")}</p>
      </header>
      <SettingRows>
        <OpenLinksRow />
        <SettingRow label={t("workspaceSites")} description={pv("workspaceHint")} control={
          <button type="button" className="inline-flex items-center gap-1 text-sm text-[var(--fg)] underline underline-offset-2" onClick={onOpenWorkspaces}>
            {pv("workspaces")}<ArrowRightIcon aria-hidden="true" className="h-3.5 w-3.5 shrink-0" />
          </button>
        } />
      </SettingRows>
      <ChatSiteGrants active={active} />
      <section data-setting-label={t("logins")} className={`${cardClass} flex flex-col gap-4`}>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0 flex-1 basis-full @lg:basis-0">
            <h3 data-setting-name className="relative text-[17px] font-semibold">{pv("loginInformation")}</h3>
            <p className="mt-1 text-sm leading-relaxed text-[var(--muted)]">{pv("loginDescription")}</p>
          </div>
          {!form && <button type="button" className={`${primaryButtonClass} flex items-center gap-1.5`} disabled={!loaded} onClick={() => setForm({ login: null })}>
            <PlusIcon aria-hidden="true" className="h-4 w-4" /> {pv("addLogin")}
          </button>}
        </div>
        <LoginSecurity />
        {!data.keychain && (
          <div role="alert" className="flex gap-3 rounded-xl border border-[var(--danger)] px-4 py-3 text-sm">
            <AlertCircleIcon className="mt-0.5 h-4 w-4 shrink-0 text-[var(--danger)]" />
            <p>{pv("noKeychain")}</p>
          </div>
        )}
        {actionError && <p role="alert" className="break-words text-sm text-[var(--danger)]">{actionError}</p>}
        {form && <LoginForm login={form.login} taken={new Set(data.secrets.map((s) => s.name))} onDone={finished} onCancel={() => setForm(null)} />}
        <FetchRetry status={status} error={error} onRetry={retry} />
        {status === "success" && logins.length === 0 && !form && <EmptyLogins />}
        {logins.length > 0 && (
          <ul className="divide-y divide-[var(--border)]" aria-label={t("logins")}>
            {logins.map((login) => (
              <li key={login.name} className="flex flex-wrap items-center gap-x-4 gap-y-2 py-3.5">
                <div className="min-w-0 flex-1 basis-full break-words @lg:basis-0">
                  <div className="font-mono text-[15px]">{login.hosts.join(", ")}</div>
                  <div className="mt-1 text-sm text-[var(--muted)]">{login.username} · <span className="font-mono text-xs">{login.name}</span></div>
                </div>
                <div className="flex flex-wrap gap-2">
                  <button type="button" className={secondaryButtonClass} disabled={!data.keychain || form !== null} onClick={() => setForm({ login })}>{pv("change")}</button>
                  <button type="button" className={secondaryButtonClass} onClick={() => setRemoving(login)}>{pv("delete")}</button>
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>

      {canClearBrowsingData() && <ClearBrowsingData />}

      {removing && (
        <ConfirmDialog
          title={pv("deleteLogin", { name: removing.hosts[0] })}
          description={pv("deleteHint")}
          onCancel={() => setRemoving(null)}
          onConfirm={() => void confirmRemove()}
        />
      )}
    </div>
  );
}

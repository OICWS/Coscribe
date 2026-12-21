import { t } from "../../lib/i18n";
import { useState } from "react";
import { canClearBrowsingData, clearBrowsingData } from "../../lib/electron";
import { deleteSecret, getSecrets, saveSecret } from "../../lib/rest";
import { useFetchOnActive } from "../../lib/useFetchOnActive";
import type { SecretInfo, SecretsResponse } from "../../types/settings";
import { ConfirmDialog } from "../ConfirmDialog";
import { AlertCircleIcon, PlusIcon } from "../icons";
import { FetchRetry } from "./FetchRetry";
import { loginName } from "./loginName";
import { fieldClass, primaryButtonClass, secondaryButtonClass, SettingRow } from "./SettingRow";

const EMPTY: SecretsResponse = { keychain: true, secrets: [] };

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
  const title = login ? `Change the login for ${login.hosts[0]}` : "Add a login";
  return (
    <section className="rounded-xl border border-[var(--border)] p-5" aria-label={title}>
      <h3 className="text-[17px] font-medium">{title}</h3>
      <div className="mt-4 flex max-w-lg flex-col gap-4">
        {!login && (
          <label className="flex flex-col gap-1 text-sm">
            Site
            <input className={`${fieldClass} font-mono`} value={site} placeholder="oa.example.com" autoComplete="off" spellCheck={false} onChange={(e) => setSite(e.target.value)} />
            <span className="text-xs text-[var(--muted)]">The host of its sign-in page. The password is typed only there, over https.</span>
          </label>
        )}
        <label className="flex flex-col gap-1 text-sm">
          User name
          <input className={fieldClass} value={username} autoComplete="off" spellCheck={false} onChange={(e) => setUsername(e.target.value)} />
        </label>
        <label className="flex flex-col gap-1 text-sm">
          Password
          <input className={fieldClass} type="password" value={password} autoComplete="new-password" placeholder={login ? "Unchanged" : ""} onChange={(e) => setPassword(e.target.value)} />
          <span className="text-xs text-[var(--muted)]">At least 8 characters, kept in this computer's keychain. It can't be read back here.</span>
        </label>
        {error && (
          <p role="alert" className="text-sm text-[var(--danger)]">
            {error}
          </p>
        )}
        <div className="flex gap-2">
          <button type="button" className={primaryButtonClass} disabled={!ready || saving} onClick={() => void save()}>
            {saving ? "Saving…" : "Save"}
          </button>
          <button type="button" className={secondaryButtonClass} onClick={onCancel}>
            Cancel
          </button>
        </div>
      </div>
    </section>
  );
}

function ClearBrowsingData() {
  const [note, setNote] = useState<string | null>(null);
  const clear = async () => {
    setNote((await clearBrowsingData()) ? "Cleared." : null);
  };
  return (
    <SettingRow
      label={t("browsing")}
      description="Signs you out of every site in Coscribe's browser by clearing its cookies and site data. Your own browser and the saved logins aren't affected."
      control={
        <div className="flex items-center gap-3">
          {note && <span className="text-sm text-[var(--muted)]">{note}</span>}
          <button type="button" className={secondaryButtonClass} onClick={() => void clear()}>
            Clear browsing data
          </button>
        </div>
      }
    />
  );
}

/** Settings > Browser: the logins the assistant may sign in with, and the browser's own data. */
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
    <div className="flex flex-col gap-5">
      <div data-setting-label={t("logins")} className="flex items-center gap-3">
        <h2 className="mr-1 text-[22px] font-semibold">Browser</h2>
        <div className="flex-1" />
        <button type="button" className={`${primaryButtonClass} flex items-center gap-1.5`} disabled={!loaded || form !== null} onClick={() => setForm({ login: null })}>
          <PlusIcon className="h-4 w-4" /> Add login
        </button>
      </div>

      <div className="rounded-xl bg-[var(--card-bg)] px-5 py-4 text-sm leading-relaxed">
        <p>
          Saved logins let the assistant sign in to a site in its browser without asking you each time. It sees the site and
          the user name, never the password, which is typed only into that site's own page over https. Give a login to the
          conversations that need it in their workspace (right-click a conversation &gt; Edit workspace &gt; Secrets).
        </p>
        <p className="mt-2 text-[var(--muted)]">
          Which sites a workspace may open, and whether it asks first, is set per workspace.{" "}
          <button type="button" className="underline" onClick={onOpenWorkspaces}>
            Open Workspaces
          </button>
        </p>
      </div>

      {!data.keychain && (
        <div role="alert" className="flex gap-3 rounded-xl border border-[var(--danger)] px-5 py-4 text-sm">
          <AlertCircleIcon className="mt-0.5 h-4 w-4 shrink-0 text-[var(--danger)]" />
          <p>This computer has no keychain, so a login can't be saved here: passwords are never written to a plain file.</p>
        </div>
      )}
      {actionError && (
        <p role="alert" className="text-sm text-[var(--danger)]">
          {actionError}
        </p>
      )}
      {form && <LoginForm login={form.login} taken={new Set(data.secrets.map((s) => s.name))} onDone={finished} onCancel={() => setForm(null)} />}

      <FetchRetry status={status} error={error} onRetry={retry} />
      {status === "success" && logins.length === 0 && !form && <p className="py-6 text-center text-sm text-[var(--muted)]">No saved logins yet.</p>}
      {logins.length > 0 && (
        <ul className="divide-y divide-[var(--border)]" aria-label={t("logins")}>
          {logins.map((login) => (
            <li key={login.name} className="flex flex-wrap items-center gap-x-4 gap-y-2 py-3.5">
              <div className="min-w-0 flex-1">
                <div className="font-mono text-[15px]">{login.hosts.join(", ")}</div>
                <div className="mt-1 text-sm text-[var(--muted)]">
                  {login.username} · <span className="font-mono text-xs">{login.name}</span>
                </div>
              </div>
              <div className="flex shrink-0 gap-2">
                <button type="button" className={secondaryButtonClass} disabled={!data.keychain || form !== null} onClick={() => setForm({ login })}>
                  Change
                </button>
                <button type="button" className={secondaryButtonClass} onClick={() => setRemoving(login)}>
                  Delete
                </button>
              </div>
            </li>
          ))}
        </ul>
      )}

      {canClearBrowsingData() && <ClearBrowsingData />}

      {removing && (
        <ConfirmDialog
          title={`Delete the login for ${removing.hosts[0]}?`}
          description="It is removed from the keychain and from every workspace that was given it. This can't be undone."
          onCancel={() => setRemoving(null)}
          onConfirm={() => void confirmRemove()}
        />
      )}
    </div>
  );
}

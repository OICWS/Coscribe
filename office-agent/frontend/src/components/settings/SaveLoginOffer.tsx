import { useEffect, useState } from "react";
import { type BrowserLoginOffer, onBrowserLoginOffer } from "../../lib/electron";
import { getSecrets, giveThreadSecret, saveSecret } from "../../lib/rest";
import { KeyIcon } from "../icons";
import { loginName } from "./loginName";

/** The offer, or null when there is nothing to ask: no keychain, or this user name is already
 * saved for the site (a changed password is changed in Settings › Browser). */
async function worthOffering(offer: BrowserLoginOffer): Promise<{ offer: BrowserLoginOffer; taken: Set<string> } | null> {
  const { keychain, secrets } = await getSecrets();
  if (!keychain) return null;
  if (secrets.some((s) => s.username === offer.username && s.hosts.includes(offer.host))) return null;
  return { offer, taken: new Set(secrets.map((s) => s.name)) };
}

/** After the person signs in by hand in the Browser panel: keep that login (decision 0064). Saved,
 * it joins this conversation's workspace, so the assistant can sign in there next time. */
export function SaveLoginOffer({ threadId }: { threadId: string }) {
  const [pending, setPending] = useState<{ offer: BrowserLoginOffer; taken: Set<string> } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  useEffect(
    () =>
      onBrowserLoginOffer((offer) => {
        if (offer.threadId !== threadId) return;
        void worthOffering(offer)
          .then((next) => {
            setError(null);
            if (next) setPending(next);
          })
          .catch(() => undefined);
      }),
    [threadId],
  );

  if (!pending) return null;
  const { offer, taken } = pending;
  const save = async () => {
    setSaving(true);
    const name = loginName(offer.host, taken);
    const saved = await saveSecret(name, { value: offer.password, hosts: [offer.host], username: offer.username });
    const given = "error" in saved ? saved : await giveThreadSecret(threadId, name);
    setSaving(false);
    if ("error" in given) setError(given.error);
    else setPending(null);
  };

  return (
    <div role="alertdialog" aria-label="Save login" className="mx-2 mb-1.5 flex flex-col gap-2.5 rounded-xl border border-[var(--border)] bg-[var(--bg)] p-3 shadow-[var(--shadow)]">
      <div className="flex items-start gap-2.5">
        <KeyIcon className="mt-0.5 h-4 w-4 shrink-0 text-[var(--muted)]" />
        <div className="min-w-0 text-sm">
          <p className="font-medium">
            Save the login for <span className="break-all">{offer.host}</span>?
          </p>
          <p className="mt-0.5 text-[13px] text-[var(--muted)]">
            {offer.username}'s password is kept in this computer's keychain, and Coscribe can sign in here for this workspace's conversations. The
            assistant never sees the password.
          </p>
          {error && (
            <p role="alert" className="mt-1 text-[13px] text-[var(--danger)]">
              {error}
            </p>
          )}
        </div>
      </div>
      <div className="flex flex-wrap justify-end gap-1.5">
        <button type="button" className="h-7 rounded-lg border border-[var(--border)] px-2.5 text-[13px] hover:bg-[var(--card-bg)]" onClick={() => setPending(null)}>
          Not now
        </button>
        <button
          type="button"
          disabled={saving}
          className="h-7 rounded-lg bg-[var(--primary)] px-2.5 text-[13px] font-medium text-[var(--primary-fg)] hover:bg-[var(--primary-hover)]"
          onClick={() => void save()}
        >
          {saving ? "Saving…" : "Save"}
        </button>
      </div>
    </div>
  );
}

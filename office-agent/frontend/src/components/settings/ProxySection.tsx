import { useAppearance } from "../../lib/appearance";
import { t } from "../../lib/i18n";
import { useEffect, useState } from "react";
import { getProxySettings, saveProxySettings, testProxySettings } from "../../lib/rest";
import type { ProxyMode, ProxySettings, ProxyUpdate } from "../../types/proxy";
import { SegmentedControl } from "./SegmentedControl";
import { fieldClass, secondaryButtonClass, SettingRow, SettingRows, SettingsSection } from "./SettingRow";

const MODES = [
  { value: "system", label: "system", title: "systemProxy" },
  { value: "manual", label: "manual", title: "manualProxy" },
  { value: "none", label: "noProxy", title: "noProxy" },
] as const;

interface Draft {
  mode: ProxyMode;
  address: string;
  bypass: string;
  username: string;
  /** What was typed; blank keeps the saved password. */
  password: string;
  clearPassword: boolean;
}

function draftOf(saved: ProxySettings): Draft {
  return { mode: saved.mode, address: saved.address, bypass: saved.bypass, username: saved.username, password: "", clearPassword: false };
}

function updateOf(draft: Draft): ProxyUpdate {
  return {
    mode: draft.mode,
    address: draft.address,
    bypass: draft.bypass,
    username: draft.username,
    password: draft.clearPassword ? "" : draft.password || null,
  };
}

function modeDescription(saved: ProxySettings, mode: ProxyMode): string {
  if (mode === "manual") return t("manualInfo");
  if (mode === "none") return t("noProxyInfo");
  const now = saved.mode === "system" && saved.active ? t("proxyNow", { active: saved.active }) : "";
  return t("systemInfo", { now });
}

function Field({
  label,
  value,
  placeholder,
  type = "text",
  onChange,
}: {
  label: string;
  value: string;
  placeholder?: string;
  type?: "text" | "password";
  onChange: (value: string) => void;
}) {
  return (
    <input aria-label={label} type={type} autoComplete="off" className={`${fieldClass} w-64`} value={value} placeholder={placeholder} onChange={(e) => onChange(e.target.value)} />
  );
}

function ManualFields({ saved, draft, change }: { saved: ProxySettings; draft: Draft; change: (fields: Partial<Draft>) => void }) {
  // The server keeps a saved password only for the address and user name it was saved with.
  const keepsSaved = saved.password_set && draft.address.trim() === saved.address && draft.username.trim() === saved.username;
  function passwordPlaceholder() {
    if (draft.clearPassword) return t("willRemove");
    if (keepsSaved) return t("saved");
    return t(saved.password_set ? "reenter" : "optional");
  }
  return (
    <>
      <SettingRow
        label={t("address")}
        description={t("addressInfo")}
        control={<Field label={t("proxyAddress")} value={draft.address} placeholder="http://proxy.example.com:8080" onChange={(address) => change({ address })} />}
      />
      <SettingRow
        label={t("bypassHosts")}
        description={t("bypassHostsInfo")}
        control={<Field label={t("proxyBypass")} value={draft.bypass} placeholder="localhost, 127.0.0.1" onChange={(bypass) => change({ bypass })} />}
      />
      <SettingRow
        label={t("userName")}
        description={t("userNameInfo")}
        control={<Field label={t("proxyUser")} value={draft.username} placeholder={t("optional")} onChange={(username) => change({ username })} />}
      />
      {draft.username && (
        <SettingRow
          label={t("password")}
          description={
            saved.keychain
              ? t("keychain")
              : t("noKeychain")
          }
          control={
            <div className="flex items-center gap-2">
              <Field
                label={t("proxyPassword")}
                type="password"
                value={draft.password}
                placeholder={passwordPlaceholder()}
                onChange={(password) => change({ password, clearPassword: false })}
              />
              {keepsSaved && !draft.clearPassword && (
                <button type="button" className={secondaryButtonClass} onClick={() => change({ password: "", clearPassword: true })}>
                  {t("remove")}
                </button>
              )}
            </div>
          }
        />
      )}
    </>
  );
}

/** Settings › General › Proxy: System, Manual or No proxy. A choice is saved as it is made, the
 * manual fields when focus leaves them, and Coscribe then tries the connection itself. A change
 * applies after a restart. */
export function ProxySection() {
  const chinese = useAppearance().uiLanguage === "zh-CN";
  const [saved, setSaved] = useState<ProxySettings | null>(null);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [note, setNote] = useState<{ text: (chinese: boolean) => string; error: boolean } | null>(null);

  useEffect(() => {
    getProxySettings()
      .then((settings) => {
        setSaved(settings);
        setDraft(draftOf(settings));
      })
      .catch(() => setNote({ text: () => t("readProxyError"), error: true }));
  }, []);

  if (!saved || !draft) {
    return <SettingsSection title={t("proxy")}>{note && <span className="text-sm text-[var(--danger)]">{note.text(chinese)}</span>}</SettingsSection>;
  }

  const apply = async (next: Draft) => {
    if (JSON.stringify(next) === JSON.stringify(draftOf(saved))) return;
    if (next.mode === "manual" && !next.address.trim()) return;
    const update = updateOf(next);
    const result = await saveProxySettings(update);
    if ("error" in result) {
      setNote({ text: (zh) => zh ? t("proxyNotSaved") : result.error, error: true });
      return;
    }
    setSaved(result);
    setDraft(draftOf(result));
    const check = await testProxySettings(update);
    if ("ok" in check && check.ok) {
      const { target, proxy } = check;
      setNote({ text: () => proxy ? t("reachedProxy", { target, proxy }) : t("reachedDirect", { target }), error: false });
    } else {
      // HTTPS tunnels can reject authentication before a status reaches the target.
      const refused = check.error === "The proxy asks for a user name and password, or did not accept these.";
      const advice = refused || ("status" in check && check.status === 407) ? "proxyCredentials" : "proxyRetry";
      setNote({
        text: (zh) => {
          if (zh) return t("proxyFailure", { reason: t(advice) });
          const reason = "ok" in check ? check.error ?? t("unreachable", { target: check.target }) : check.error;
          return t("proxyFailure", { reason });
        },
        error: true,
      });
    }
  };
  const change = (fields: Partial<Draft>) => {
    const next = { ...draft, ...fields };
    setDraft(next);
    setNote(null);
    if (fields.mode) void apply(next);
  };

  return (
    <SettingsSection title={t("proxy")} description={t("proxyInfo")}>
      <div onBlur={(event) => !event.currentTarget.contains(event.relatedTarget) && void apply(draft)}>
        <SettingRows>
          <SettingRow
            label={t("proxy")}
            description={
              <>
                {modeDescription(saved, draft.mode)}
                {note && <span className={`mt-1 block ${note.error ? "text-[var(--danger)]" : ""}`}>{note.text(chinese)}</span>}
              </>
            }
            control={<SegmentedControl value={draft.mode} options={MODES.map(({ value, label, title }) => ({ value, label: t(label), title: t(title) }))} onChange={(mode) => change({ mode })} />}
          />
          {draft.mode === "manual" && <ManualFields saved={saved} draft={draft} change={change} />}
        </SettingRows>
      </div>
    </SettingsSection>
  );
}
